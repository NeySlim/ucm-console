import pytest

from tests.support.audit import execute, rows
from tests.support.operators import as_operator
from ucm_console import cli, crypto, policy, settings

NETWORKS = "access.allowed_networks"


@pytest.fixture
def admin(app):
    policy.set_fresh_code_checker(app, lambda operator, decl: True)
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "10.0.0.5"
    return as_operator(client, "console_admin")


def _stored(app, key):
    with app.app_context():
        return settings.get(key)


def test_action_fails_when_its_entry_cannot_be_written(app, admin):
    assert admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]}).status_code == 200
    entry = rows(app)[-1]
    assert (entry["action"], entry["result"]) == ("settings_changed", "ok")

    # the journal refuses every write from now on: the change goes back with its entry
    execute(app, "DROP TABLE audit_log")
    resp = admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/16"]})
    assert resp.status_code == 500
    assert _stored(app, NETWORKS) == ["10.0.0.0/8"]


def test_key_rotation_fails_when_its_entry_cannot_be_written(app, config, monkeypatch):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    key_file = config.data_dir / "master.key"
    key_file.write_bytes(config.key)
    key_file.chmod(0o600)
    monkeypatch.setenv("CONSOLE_DATA_DIR", str(config.data_dir))
    monkeypatch.setenv("CONSOLE_DATABASE_URL", config.database_url)
    with app.app_context():
        sealed = crypto.seal("alpha", config.key)

    execute(app, "CREATE TABLE probe_sealed (id INTEGER PRIMARY KEY, secret TEXT)")
    execute(app, "INSERT INTO probe_sealed (id, secret) VALUES (1, :v)", {"v": sealed})
    monkeypatch.setattr(crypto, "_REGISTRY", set(crypto._REGISTRY) | {("probe_sealed", "secret")})

    execute(app, "DROP TABLE audit_log")
    assert cli.main(["rotate-key"]) != 0
    assert key_file.read_bytes() == config.key
    assert not (config.data_dir / "master.key.new").exists()
    with app.app_context():
        from sqlalchemy import text

        from ucm_console import db
        with db.engine().connect() as conn:
            token = conn.execute(text("SELECT secret FROM probe_sealed")).scalar_one()
    assert crypto.unseal(token, config.key) == "alpha"


def _scalar(app, sql, params=None):
    from sqlalchemy import text

    from ucm_console import db
    with db.engine_of(app).connect() as conn:
        return conn.execute(text(sql), params or {}).scalar()


def test_operator_and_account_actions_fail_without_their_entry(auth):
    from tests.support.auth import PASSWORD

    _, secret = auth.operator("dana")
    sam, _ = auth.operator("sam", role="fleet_viewer")
    b, other = auth.browser(), auth.browser()
    auth.sign_in(b, "dana", secret)
    auth.sign_in(other, "dana", secret)
    app = auth.app
    hash_before = _scalar(app, "SELECT password_hash FROM operators WHERE username = 'dana'")
    sessions_before = _scalar(app, "SELECT COUNT(*) FROM sessions")
    execute(app, "DROP TABLE audit_log")

    def fresh():
        return {"X-Fresh-Code": auth.fresh(secret)}

    assert b.post("/api/v1/operators", json={"username": "lee", "role": "fleet_viewer"},
                  headers=fresh()).status_code == 500
    assert _scalar(app, "SELECT COUNT(*) FROM operators") == 2
    assert b.patch(f"/api/v1/operators/{sam}", json={"role": "console_admin"}, headers=fresh()).status_code == 500
    assert _scalar(app, "SELECT role FROM operators WHERE id = :i", {"i": sam}) == "fleet_viewer"
    assert b.post(f"/api/v1/operators/{sam}/reset-password", headers=fresh()).status_code == 500
    assert _scalar(app, "SELECT must_change_password FROM operators WHERE id = :i", {"i": sam}) == 0
    assert b.put("/api/v1/account/password", json={"current_password": PASSWORD, "new_password": "a new passphrase"},
                 headers=fresh()).status_code == 500
    assert _scalar(app, "SELECT password_hash FROM operators WHERE username = 'dana'") == hash_before
    assert b.delete("/api/v1/account/sessions", headers=fresh()).status_code == 500
    assert b.post("/api/v1/auth/logout").status_code == 500
    assert _scalar(app, "SELECT COUNT(*) FROM sessions") == sessions_before
    assert other.get("/api/v1/account/sessions").status_code == 200
    # a sign-in that cannot be written opens no session
    resp = auth.browser().post("/api/v1/auth/login", json={"username": "sam", "password": PASSWORD})
    assert resp.status_code == 500
    assert _scalar(app, "SELECT COUNT(*) FROM sessions") == sessions_before
