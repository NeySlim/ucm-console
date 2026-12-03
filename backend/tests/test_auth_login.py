from tests.support.auth import PASSWORD
from tests.support import audit as journal


def test_password_then_totp_opens_a_session(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    assert b.get("/api/v1/settings").status_code == 401

    resp = b.post("/api/v1/auth/login", json={"username": "Dana", "password": PASSWORD})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["state"] == "second_factor"
    # the password alone opens nothing
    assert b.get("/api/v1/settings").status_code == 401

    resp = b.post("/api/v1/auth/second-factor", json={"code": auth.fresh(secret)})
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["state"] == "active"
    assert data["operator"]["role"] == "console_admin"
    assert b.get("/api/v1/settings").status_code == 200
    session = b.get("/api/v1/auth/session").get_json()["data"]
    assert session["state"] == "active" and session["operator"]["username"] == "dana"


def test_refusal_is_the_same_for_unknown_and_wrong_password(auth):
    auth.operator("dana")
    seen = []
    for username, password in (("dana", "wrong password!"), ("nobody", "wrong password!"), ("nobody", PASSWORD)):
        b = auth.browser()
        resp = b.post("/api/v1/auth/login", json={"username": username, "password": password})
        seen.append((resp.status_code, resp.get_json(), resp.headers.get("Set-Cookie"), resp.headers.get("Retry-After")))
    assert seen[0] == seen[1] == seen[2]
    assert seen[0][0] == 401 and seen[0][1]["error"]["code"] == "refused" and seen[0][2] is None
    entries = journal.entries(auth.app)
    failed = [(e["action"], e["details"]["username"]) for e in entries if e["result"] == "failed"]
    assert failed == [("sign_in_failed", "dana"), ("unknown_account", "nobody"), ("unknown_account", "nobody")]
    assert not any("wrong password" in repr(e) or PASSWORD in repr(e) for e in entries)


def test_disabled_account_is_refused(auth):
    _, secret = auth.operator("dana", state="disabled")
    b = auth.browser()
    resp = b.post("/api/v1/auth/login", json={"username": "dana", "password": PASSWORD})
    assert resp.status_code == 403
    assert resp.get_json()["error"]["code"] == "disabled"
    assert b.cookie() is None
    assert b.post("/api/v1/auth/second-factor", json={"code": auth.fresh(secret)}).status_code == 401
    # without the right password a disabled account answers like an unknown one
    resp = b.post("/api/v1/auth/login", json={"username": "dana", "password": "wrong password!"})
    assert resp.status_code == 401 and resp.get_json()["error"]["code"] == "refused"


def _counts(app):
    from sqlalchemy import text

    from ucm_console import db
    with db.engine_of(app).connect() as conn:
        return tuple(conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
                     for t in ("sign_in_attempts", "sign_in_failures"))


def test_name_or_password_that_is_not_utf8_is_refused_counted_and_audited(auth):
    b = auth.browser()
    for body in ('{"username": "da\\ud800na", "password": "wrong password!"}',
                 '{"username": "dana", "password": "pass\\udfffword!!"}'):
        before = _counts(auth.app)
        resp = b.post("/api/v1/auth/login", data=body, content_type="application/json")
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "bad_request"
        after = _counts(auth.app)
        assert after == (before[0] + 1, before[1] + 1)
    failed = [e for e in journal.entries(auth.app) if e["details"] and e["details"].get("reason") == "not_utf8"]
    assert len(failed) == 2 and failed[0]["details"]["username"] == "da\\ud800na"


def test_name_with_nul_is_refused_counted_and_audited(auth):
    # PostgreSQL text cannot hold NUL: the name is refused like text that is not UTF-8, never a 500
    b = auth.browser()
    before = _counts(auth.app)
    resp = b.post("/api/v1/auth/login", json={"username": "da\x00na", "password": "wrong password!"})
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "bad_request"
    after = _counts(auth.app)
    assert after == (before[0] + 1, before[1] + 1)
    failed = [e for e in journal.entries(auth.app) if e["details"] and e["details"].get("reason") == "not_utf8"]
    assert len(failed) == 1
