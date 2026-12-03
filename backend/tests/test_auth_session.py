from sqlalchemy import text

from ucm_console import db
from ucm_console.auth import guard, sessions


def _rows(auth):
    with db.engine_of(auth.app).connect() as conn:
        return conn.execute(text("SELECT id_hash, operator_id, state FROM sessions")).all()


def _attributes(header):
    parts = [p.strip() for p in header.split(";")]
    return parts[0].split("=", 1)[0], {p.split("=", 1)[0].lower(): (p.split("=", 1) + [""])[1] for p in parts[1:]}


def test_cookie_attributes(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    resp = b.post("/api/v1/auth/login", json={"username": "dana", "password": "correct horse battery staple"})
    second = b.post("/api/v1/auth/second-factor", json={"code": auth.fresh(secret)})
    for r in (resp, second):
        name, attrs = _attributes(r.headers["Set-Cookie"])
        assert name == sessions.COOKIE == "__Host-ucm_console_session"
        assert "secure" in attrs and "httponly" in attrs
        assert attrs["samesite"] == "Strict" and attrs["path"] == "/"
        assert "domain" not in attrs and "expires" not in attrs and "max-age" not in attrs


def test_session_id_changes_at_sign_in(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    # a planted value never becomes a session
    b.set_cookie(sessions.COOKIE, "planted-by-someone-else")
    b.post("/api/v1/auth/login", json={"username": "dana", "password": "correct horse battery staple"})
    after_password = b.cookie()
    assert after_password not in (None, "planted-by-someone-else")
    b.post("/api/v1/auth/second-factor", json={"code": auth.fresh(secret)})
    signed_in = b.cookie()
    assert signed_in != after_password
    assert len(_rows(auth)) == 1

    # the id of the password step opens nothing any more
    other = auth.browser()
    other.set_cookie(sessions.COOKIE, after_password)
    assert other.get("/api/v1/auth/session").get_json()["data"]["state"] == "anonymous"

    # a new sign-in replaces the session it came with
    auth.sign_in(b, "dana", secret)
    assert b.cookie() != signed_in
    assert len(_rows(auth)) == 1


def test_session_id_changes_when_role_changes(auth):
    _, admin_secret = auth.operator("dana")
    _, sam_secret = auth.operator("sam")
    a, s = auth.browser(), auth.browser()
    auth.sign_in(a, "dana", admin_secret)
    auth.sign_in(s, "sam", sam_secret)
    sam_old = s.cookie()
    assert s.get("/api/v1/account/sessions").status_code == 200
    sam_id = s.get("/api/v1/auth/session").get_json()["data"]["operator"]["id"]

    resp = a.patch(f"/api/v1/operators/{sam_id}", json={"role": "fleet_viewer"},
                   headers={"X-Fresh-Code": auth.fresh(admin_secret)})
    assert resp.status_code == 200, resp.get_json()
    # sam's session stays in the base under a new id; the old cookie no longer opens it
    assert [r.operator_id for r in _rows(auth)].count(sam_id) == 1
    assert s.get("/api/v1/account/sessions").status_code == 401

    # an admin who changes their own role keeps working, under a new id
    dana_old = a.cookie()
    dana_id = a.get("/api/v1/auth/session").get_json()["data"]["operator"]["id"]
    resp = a.patch(f"/api/v1/operators/{sam_id}", json={"role": "console_admin"},
                   headers={"X-Fresh-Code": auth.fresh(admin_secret)})
    assert resp.status_code == 200
    resp = a.patch(f"/api/v1/operators/{dana_id}", json={"role": "fleet_operator"},
                   headers={"X-Fresh-Code": auth.fresh(admin_secret)})
    assert resp.status_code == 200, resp.get_json()
    assert a.cookie() != dana_old
    me = a.get("/api/v1/auth/session").get_json()["data"]
    assert me["state"] == "active" and me["operator"]["role"] == "fleet_operator"
    stale = auth.browser()
    stale.set_cookie(sessions.COOKIE, dana_old)
    assert stale.get("/api/v1/account/sessions").status_code == 401
    assert sam_old != s.cookie() or s.get("/api/v1/account/sessions").status_code == 401


def test_logout_closes_server_side(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    value = b.cookie()
    assert len(_rows(auth)) == 1
    assert b.post("/api/v1/auth/logout").status_code == 200
    assert _rows(auth) == []
    assert b.cookie() is None
    replay = auth.browser()
    replay.set_cookie(sessions.COOKIE, value)
    assert replay.get("/api/v1/account/sessions").status_code == 401


def test_idle_expiry(auth):
    _, secret = auth.operator("dana")
    auth.set(guard.IDLE_MINUTES, 5)
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    for _ in range(3):
        auth.clock.advance(4 * 60)
        assert b.get("/api/v1/account/sessions").status_code == 200
    auth.clock.advance(5 * 60 + 1)
    resp = b.get("/api/v1/account/sessions")
    assert resp.status_code == 401
    assert resp.get_json()["error"]["code"] == "session_expired"
    assert _rows(auth) == []
    assert b.get("/api/v1/auth/session").get_json()["data"]["state"] == "anonymous"


def test_write_without_csrf_token_is_refused(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    token = b.environ_base.pop("HTTP_X_CSRF_TOKEN")
    code = auth.fresh(secret)
    for headers in ({"X-Fresh-Code": code}, {"X-Fresh-Code": code, "X-CSRF-Token": "0" * 64}):
        resp = b.post("/api/v1/account/backup-codes", headers=headers)
        assert resp.status_code == 403
        assert resp.get_json()["error"]["code"] == "csrf_refused"
    assert b.post("/api/v1/auth/logout").status_code == 403
    assert len(_rows(auth)) == 1
    # refused before the step-up: the code was not spent
    resp = b.post("/api/v1/account/backup-codes", headers={"X-Fresh-Code": code, "X-CSRF-Token": token})
    assert resp.status_code == 200
    # a read needs no token
    assert b.get("/api/v1/account/backup-codes").status_code == 200
