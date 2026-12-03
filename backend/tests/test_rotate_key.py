import stat

import pytest
from sqlalchemy import text

from ucm_console import cli, crypto, db, migrate

TABLES = (("probe_a", "secret"), ("probe_b", "token"))
PLAIN = {"probe_a": ["alpha", "beta", None], "probe_b": ["gamma", "delta"]}


@pytest.fixture
def sealed(app, config, monkeypatch):
    monkeypatch.setattr(crypto, "_REGISTRY", set(crypto._REGISTRY) | set(TABLES))
    engine = db.engine_of(app)
    with engine.begin() as conn:
        for table, column in TABLES:
            conn.execute(text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, {column} TEXT)"))
            for i, value in enumerate(PLAIN[table], start=1):
                token = crypto.seal(value, config.key) if value is not None else None
                conn.execute(text(f"INSERT INTO {table} (id, {column}) VALUES (:i, :v)"), {"i": i, "v": token})
    migrate.upgrade(engine)
    return engine


def _values(engine):
    out = {}
    with engine.connect() as conn:
        for table, column in TABLES:
            out[table] = [r[0] for r in conn.execute(text(f"SELECT {column} FROM {table} ORDER BY id"))]
    return out


def _opened_by(engine, key):
    out = {}
    for table, tokens in _values(engine).items():
        out[table] = [crypto.unseal(t, key) if t is not None else None for t in tokens]
    return out


def _file_key_env(monkeypatch, config):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    key_file = config.data_dir / "master.key"
    key_file.write_bytes(config.key)
    key_file.chmod(0o600)
    monkeypatch.setenv("CONSOLE_DATA_DIR", str(config.data_dir))
    monkeypatch.setenv("CONSOLE_DATABASE_URL", config.database_url)
    return key_file


def test_registered_columns_are_resealed(sealed, config, monkeypatch, capsys):
    new = crypto.generate_key()
    assert crypto.rotate(sealed, config.key, new) == 4
    assert _opened_by(sealed, new) == PLAIN
    with pytest.raises(crypto.SealError):
        _opened_by(sealed, config.key)

    # the command: master.key replaced by the new key, the old one is gone
    key_file = _file_key_env(monkeypatch, config)
    key_file.write_bytes(new)
    assert cli.main(["rotate-key"]) == 0
    newest = key_file.read_bytes().strip()
    assert newest not in (new, config.key)
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    assert not (config.data_dir / "master.key.new").exists()
    assert _opened_by(sealed, newest) == PLAIN
    out = capsys.readouterr()
    assert newest.decode() not in out.out + out.err


def test_failure_midway_keeps_old_key_valid(sealed, config, monkeypatch):
    real = crypto._reseal
    calls = []

    def failing(old_f, new_f, token):
        calls.append(token)
        if len(calls) == 3:
            raise RuntimeError("disk full")
        return real(old_f, new_f, token)

    monkeypatch.setattr(crypto, "_reseal", failing)
    before = _values(sealed)
    with pytest.raises(RuntimeError):
        crypto.rotate(sealed, config.key, crypto.generate_key())
    assert _values(sealed) == before
    assert _opened_by(sealed, config.key) == PLAIN

    # the command leaves master.key and the base as they were
    key_file = _file_key_env(monkeypatch, config)
    calls.clear()
    assert cli.main(["rotate-key"]) != 0
    assert key_file.read_bytes() == config.key
    assert not (config.data_dir / "master.key.new").exists()
    assert _opened_by(sealed, config.key) == PLAIN


def test_key_from_the_environment_goes_to_a_new_file(sealed, config, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CONSOLE_DATA_DIR", str(config.data_dir))
    monkeypatch.setenv("CONSOLE_DATABASE_URL", config.database_url)
    monkeypatch.setenv("CONSOLE_KEY_ENCRYPTION_KEY", config.key.decode())
    assert cli.main(["rotate-key"]) == 2
    assert _opened_by(sealed, config.key) == PLAIN

    target = tmp_path / "new.key"
    assert cli.main(["rotate-key", "--new-key-file", str(target)]) == 0
    new = target.read_bytes().strip()
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert _opened_by(sealed, new) == PLAIN
    assert not (config.data_dir / "master.key").exists()
    out = capsys.readouterr()
    assert new.decode() not in out.out + out.err


def test_refused_while_the_console_serves(sealed, config, monkeypatch, capsys):
    import gunicorn.app.base

    key_file = _file_key_env(monkeypatch, config)
    seen = {}

    def serving(self):
        # what an operator gets when rotate-key runs beside a console that serves
        seen["rotate"] = cli.main(["rotate-key"])

    monkeypatch.setattr(gunicorn.app.base.BaseApplication, "run", serving)
    assert cli.main(["serve"]) == 0
    assert seen["rotate"] == 2
    assert "holds this data directory: stop it first" in capsys.readouterr().err
    assert key_file.read_bytes() == config.key
    assert not (config.data_dir / "master.key.new").exists()
    assert _opened_by(sealed, config.key) == PLAIN

    # once it has stopped, the rotation goes through
    assert cli.main(["rotate-key"]) == 0


def test_serve_waits_for_no_rotation(sealed, config, monkeypatch, capsys):
    import gunicorn.app.base

    _file_key_env(monkeypatch, config)
    started = []
    monkeypatch.setattr(gunicorn.app.base.BaseApplication, "run", lambda self: started.append(True))
    with cli.data_dir_lock(config.data_dir, exclusive=True):
        assert cli.main(["serve"]) == 2
    assert "rotation" in capsys.readouterr().err
    assert started == []


def test_two_rotations_get_a_neutral_refusal(sealed, config, monkeypatch, capsys):
    _file_key_env(monkeypatch, config)
    with cli.data_dir_lock(config.data_dir, exclusive=True):
        assert cli.main(["rotate-key"]) == 2
    assert "the console or another rotate-key holds this data directory" in capsys.readouterr().err


def test_unreadable_lock_is_a_plain_error(sealed, config, monkeypatch, capsys):
    import gunicorn.app.base

    _file_key_env(monkeypatch, config)
    real_open = cli.os.open

    def refused(path, *args, **kwargs):
        if str(path).endswith(cli.LOCK_FILE_NAME):
            raise PermissionError(13, "Permission denied", str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(cli.os, "open", refused)
    monkeypatch.setattr(gunicorn.app.base.BaseApplication, "run", lambda self: None)
    for argv in (["serve"], ["rotate-key"]):
        assert cli.main(argv) == 2
        err = capsys.readouterr().err
        assert err.startswith("error: ") and "console.lock" in err and "Traceback" not in err
