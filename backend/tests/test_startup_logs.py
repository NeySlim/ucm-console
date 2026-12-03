import dataclasses
import logging
import traceback

import pytest
from sqlalchemy.engine import make_url

from tests.support.database import on_postgres
from ucm_console import cli, create_app, db

PASSWORD = "Pw-4f9c2e71-never-logged"


def _with_password(url):
    return make_url(url).set(password=PASSWORD).render_as_string(hide_password=False)


def test_no_secret_in_startup_logs(app, config, monkeypatch, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    key = config.key.decode()

    # a start that works, on the base of this run
    started = create_app(config)
    db.engine_of(started).dispose()

    # the CLI path, with the key and a password URL in the environment; the base cannot be reached
    unreachable = _with_password("postgresql://console@db.invalid:5432/console")
    monkeypatch.setenv("CONSOLE_DATA_DIR", str(config.data_dir))
    monkeypatch.setenv("CONSOLE_DATABASE_URL", unreachable)
    monkeypatch.setenv("CONSOLE_KEY_ENCRYPTION_KEY", key)
    assert cli.main(["migrate"]) != 0

    # the same failure seen as an exception and its trace
    with pytest.raises(Exception) as failed:
        create_app(dataclasses.replace(config, database_url=unreachable))
    trace = "".join(traceback.format_exception(failed.value))

    out = capsys.readouterr()
    seen = "\n".join([caplog.text, out.out, out.err, trace, repr(config), str(config)])
    assert "database" in caplog.text
    assert key not in seen
    assert PASSWORD not in seen
    # a password in the query string is masked as well as the one before the host
    query = "postgresql://console@db.invalid:5432/console?password=" + PASSWORD + "&sslpassword=" + PASSWORD
    caplog.clear()
    with pytest.raises(Exception):
        create_app(dataclasses.replace(config, database_url=query))
    assert "database" in caplog.text
    assert PASSWORD not in caplog.text
    if on_postgres():
        real = make_url(config.database_url).password
        assert real and real not in seen


def test_statement_errors_carry_no_parameter(app):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    insert = text("INSERT INTO settings (key, value, updated_at) VALUES (:k, :v, :t)")
    row = {"k": "probe.secret", "v": PASSWORD, "t": "now"}
    engine = db.engine_of(app)
    with engine.begin() as conn:
        conn.execute(insert, row)
    with pytest.raises(IntegrityError) as failed, engine.begin() as conn:
        conn.execute(insert, row)
    trace = "".join(traceback.format_exception(failed.value))
    assert PASSWORD not in trace
