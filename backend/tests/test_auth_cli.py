import logging
import re

import pytest
from sqlalchemy import text

from ucm_console import audit_sink, cli, db

@pytest.fixture
def console_env(config, monkeypatch):
    monkeypatch.setenv("CONSOLE_DATA_DIR", str(config.data_dir))
    monkeypatch.setenv("CONSOLE_DATABASE_URL", config.database_url)
    monkeypatch.setenv("CONSOLE_KEY_ENCRYPTION_KEY", config.key.decode())
    made = []
    real = cli._app

    def keep(cfg):
        app = real(cfg)
        made.append(app)
        return app

    monkeypatch.setattr(cli, "_app", keep)
    return made


def _temporary(out):
    found = re.search(r"\(shown once\): (\S+)", out)
    assert found, out
    return found.group(1)


def test_create_admin_writes_an_audit_entry_as_cli(console_env, capsys, app):
    assert cli.main(["create-admin", "--username", "Root", "--email", "root@example.com"]) == 0
    _temporary(capsys.readouterr().out)
    entries = audit_sink.memory_entries(console_env[-1])
    created = [e for e in entries if e["action"] == "operators.create"]
    assert len(created) == 1
    assert created[0]["actor"] == "cli" and created[0]["result"] == "ok"
    assert created[0]["details"]["username"] == "root" and created[0]["details"]["role"] == "console_admin"
    with db.engine_of(app).connect() as conn:
        row = conn.execute(text("SELECT role, must_change_password, password_hash, totp_secret FROM operators")).one()
    assert row.role == "console_admin" and row.must_change_password == 1 and row.totp_secret is None
    # the real cost of the hash
    assert row.password_hash.startswith("pbkdf2:sha256:600000$")

    assert cli.main(["create-admin", "--username", "root"]) == 2
    assert "taken" in capsys.readouterr().err
    refused = [e for e in audit_sink.memory_entries(console_env[-1]) if e["action"] == "operators.create"]
    assert refused[-1]["result"] == "refused" and refused[-1]["actor"] == "cli"


def test_no_secret_in_logs(console_env, capsys, caplog, app, auth):
    caplog.set_level(logging.DEBUG)
    assert cli.main(["create-admin", "--username", "root"]) == 0
    printed = capsys.readouterr()
    temporary = _temporary(printed.out)
    assert printed.out.count(temporary) == 1
    secrets_seen = [temporary]

    # the whole first sign-in, through the app of the test
    b = auth.browser()
    b.post("/api/v1/auth/login", json={"username": "root", "password": temporary})
    b.post("/api/v1/auth/enroll/password", json={"new_password": "my own long passphrase"})
    secret = b.post("/api/v1/auth/enroll/totp").get_json()["data"]["secret"]
    codes = b.post("/api/v1/auth/enroll/totp/confirm", json={"code": auth.code(secret)}).get_json()["data"]["backup_codes"]
    b.post("/api/v1/auth/login", json={"username": "root", "password": "wrong but close passphrase"})
    b.post("/api/v1/auth/login", json={"username": "root", "password": "my own long passphrase"})
    b.post("/api/v1/auth/second-factor", json={"code": codes[0]})
    b.put("/api/v1/account/password", json={"current_password": "my own long passphrase",
                                            "new_password": "another long passphrase"},
          headers={"X-Fresh-Code": auth.fresh(secret)})
    secrets_seen += ["my own long passphrase", "wrong but close passphrase", "another long passphrase",
                     secret, b.cookie(), *codes]

    entries = audit_sink.memory_entries(console_env[-1]) + audit_sink.memory_entries(app)
    assert any(e["action"] == "account.password.change" and e["result"] == "ok" for e in entries)
    seen = "\n".join([caplog.text, printed.err, repr(entries)])
    for value in secrets_seen:
        assert value and value not in seen
