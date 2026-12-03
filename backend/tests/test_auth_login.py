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
    assert [e for e in entries if e["action"] == "auth.sign_in" and e["result"] == "failed"]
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
