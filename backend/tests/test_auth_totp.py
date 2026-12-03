import pyotp
from sqlalchemy import text

from tests.support.auth import PASSWORD
from ucm_console import crypto, db
from ucm_console.auth import store, totp


def _login(auth, b, username="dana"):
    resp = b.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert resp.get_json()["data"]["state"] == "second_factor"


def test_code_cannot_be_replayed(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    _login(auth, b)
    auth.clock.advance(30)
    earlier, used = pyotp.TOTP(secret).at(auth.clock.t - 30), auth.code(secret)
    assert b.post("/api/v1/auth/second-factor", json={"code": used}).status_code == 200

    # in its window: the same code, and the code of the step before
    for code in (used, earlier):
        other = auth.browser()
        _login(auth, other)
        resp = other.post("/api/v1/auth/second-factor", json={"code": code})
        assert resp.status_code == 401 and resp.get_json()["error"]["code"] == "refused"
    # and as a step-up code
    resp = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": used})
    assert resp.status_code == 403
    # after its window
    auth.clock.advance(120)
    other = auth.browser()
    _login(auth, other)
    assert other.post("/api/v1/auth/second-factor", json={"code": used}).status_code == 401
    assert other.post("/api/v1/auth/second-factor", json={"code": auth.code(secret)}).status_code == 200


def test_backup_code_works_once(auth):
    oid, secret = auth.operator("dana")
    with auth.app.app_context():
        with store.transaction() as conn:
            codes = totp.new_backup_codes(conn, oid)
    b = auth.browser()
    _login(auth, b)
    resp = b.post("/api/v1/auth/second-factor", json={"code": codes[3].lower()})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["backup_codes_left"] == 9
    b.post("/api/v1/auth/logout")
    _login(auth, b)
    resp = b.post("/api/v1/auth/second-factor", json={"code": codes[3]})
    assert resp.status_code == 401
    assert b.post("/api/v1/auth/second-factor", json={"code": codes[4]}).status_code == 200


def test_secret_is_sealed_in_the_base(auth, config):
    b = auth.browser()
    auth.operator("ari", enrolled=False)
    b.post("/api/v1/auth/login", json={"username": "ari", "password": PASSWORD})
    secret = b.post("/api/v1/auth/enroll/totp").get_json()["data"]["secret"]
    assert b.post("/api/v1/auth/enroll/totp/confirm", json={"code": auth.code(secret)}).status_code == 200

    engine = db.engine_of(auth.app)
    with engine.connect() as conn:
        stored = conn.execute(text("SELECT totp_secret FROM operators WHERE username = 'ari'")).scalar_one()
        registered = conn.execute(text("SELECT table_name, column_name FROM sealed_columns")).all()
    assert secret not in stored
    assert crypto.unseal(stored, config.key) == secret
    assert ("operators", "totp_secret") in [tuple(r) for r in registered]
    # rotate-key reseals it with the rest
    new = crypto.generate_key()
    assert crypto.rotate(engine, config.key, new) == 1
    with engine.connect() as conn:
        assert crypto.unseal(conn.execute(text("SELECT totp_secret FROM operators")).scalar_one(), new) == secret
