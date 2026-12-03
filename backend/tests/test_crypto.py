import dataclasses

import pytest
from sqlalchemy import text

from tests.support.fixtures import make_config
from ucm_console import cli, create_app, crypto, db, migrate
from ucm_console.config import load_config

PROBE = ("probe_secrets", "secret")


@pytest.fixture
def probe(monkeypatch):
    monkeypatch.setattr(crypto, "_REGISTRY", set(crypto._REGISTRY) | {PROBE})


def _probe_rows(app, *values):
    engine = db.engine_of(app)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE probe_secrets (id INTEGER PRIMARY KEY, secret TEXT)"))
        for i, value in enumerate(values, start=1):
            conn.execute(text("INSERT INTO probe_secrets (id, secret) VALUES (:i, :v)"), {"i": i, "v": value})
    # the registry row is written by `migrate`, as at a real start
    migrate.upgrade(engine)


def _env_for(monkeypatch, config, key=None):
    monkeypatch.setenv("CONSOLE_DATA_DIR", str(config.data_dir))
    monkeypatch.setenv("CONSOLE_DATABASE_URL", config.database_url)
    if key:
        monkeypatch.setenv("CONSOLE_KEY_ENCRYPTION_KEY", key.decode())


def test_seal_then_unseal():
    key = crypto.generate_key()
    token = crypto.seal("s3cret-value", key)
    assert "s3cret-value" not in token
    assert crypto.unseal(token, key) == "s3cret-value"
    with pytest.raises(crypto.SealError):
        crypto.unseal(token, crypto.generate_key())
    with pytest.raises(crypto.SealError):
        crypto.unseal(token[:-4] + "AAAA", key)


def test_start_refused_without_key_when_secrets_exist(app, config, probe, monkeypatch, capsys):
    _probe_rows(app, crypto.seal("instance api key", config.key))
    keyless = dataclasses.replace(config, key=None, key_source=None)
    with pytest.raises(crypto.StartupRefused):
        create_app(keyless)

    # the base remembers the sealed column even when the code no longer registers it
    monkeypatch.setattr(crypto, "_REGISTRY", set())
    with pytest.raises(crypto.StartupRefused):
        create_app(keyless)

    # the commands refuse too
    _env_for(monkeypatch, config)
    for argv in (["migrate"], ["rotate-key"], ["serve"]):
        assert cli.main(argv) == 2, argv
        assert "no encryption key" in capsys.readouterr().err

    # the key is never in the base
    with db.engine_of(app).connect() as conn:
        dump = " ".join(str(r) for t in ("settings", "sealed_columns", "probe_secrets")
                        for r in conn.execute(text(f"SELECT * FROM {t}")))
    assert config.key.decode() not in dump


def test_start_allowed_without_key_on_empty_base(tmp_path, db_url, probe):
    config = make_config(tmp_path, db_url, key=None)
    app = create_app(config)
    try:
        migrate.upgrade(db.engine_of(app))
        # a registered column with no value is not a secret
        _probe_rows(app, None)
        again = create_app(config)
        db.engine_of(again).dispose()
        assert app.test_client().get("/health").status_code == 200
    finally:
        db.engine_of(app).dispose()


def test_wrong_key_refuses_without_fallback(app, config, probe, monkeypatch):
    _probe_rows(app, crypto.seal("instance api key", config.key))
    wrong = crypto.generate_key()
    with pytest.raises(crypto.StartupRefused):
        create_app(dataclasses.replace(config, key=wrong))

    # the right key in master.key does not rescue a wrong key in the environment
    config.data_dir.mkdir(parents=True, exist_ok=True)
    (config.data_dir / "master.key").write_bytes(config.key)
    _env_for(monkeypatch, config, key=wrong)
    loaded = load_config()
    assert loaded.key == wrong and loaded.key_source == "env"
    with pytest.raises(crypto.StartupRefused):
        create_app(loaded)


def test_start_checks_every_sealed_value(app, config, probe):
    # the first value opens, a later one does not: the start is refused all the same
    _probe_rows(app, crypto.seal("first", config.key), crypto.seal("second", crypto.generate_key()))
    with pytest.raises(crypto.StartupRefused):
        create_app(config)


def test_refusal_names_the_key_of_an_interrupted_rotation(app, config, probe):
    # a rotation stopped between the commit and the replacement of master.key
    new = crypto.generate_key()
    _probe_rows(app, crypto.seal("instance api key", new))
    config.data_dir.mkdir(parents=True, exist_ok=True)
    pending = config.data_dir / "master.key.new"
    pending.write_bytes(crypto.generate_key())
    with pytest.raises(crypto.StartupRefused) as other:
        create_app(config)
    assert "master.key.new" not in str(other.value)

    pending.write_bytes(new + b"\n")
    # named, never used in its place
    for key in (config.key, None):
        with pytest.raises(crypto.StartupRefused) as named:
            create_app(dataclasses.replace(config, key=key, key_source="file" if key else None))
        assert "master.key.new" in str(named.value)
        assert new.decode() not in str(named.value)
        # with no key configured there is no "configured one" to replace
        assert ("configured one" in str(named.value)) is (key is not None)
