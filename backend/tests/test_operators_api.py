from sqlalchemy import text

from tests.support.audit import entries
from ucm_console import db


def _admin(auth, username="dana"):
    oid, secret = auth.operator(username)
    b = auth.browser()
    auth.sign_in(b, username, secret)
    return b, oid, secret


def _patch(auth, b, secret, oid, **body):
    return b.patch(f"/api/v1/operators/{oid}", json=body, headers={"X-Fresh-Code": auth.fresh(secret)})


def test_create_shows_temporary_password_once(auth):
    b, _, secret = _admin(auth)
    resp = b.post("/api/v1/operators", json={"username": "Sam", "display_name": "Sam Ortega", "role": "fleet_operator"},
                  headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 201
    data = resp.get_json()["data"]
    temporary = data["temporary_password"]
    assert len(temporary) >= 20
    assert data["operator"]["username"] == "sam" and data["operator"]["must_change_password"] is True
    sam = data["operator"]["id"]
    for path in ("/api/v1/operators", f"/api/v1/operators/{sam}"):
        assert temporary not in b.get(path).get_data(as_text=True)
    with db.engine_of(auth.app).connect() as conn:
        row = [str(v) for v in conn.execute(text("SELECT * FROM operators WHERE id = :i"), {"i": sam}).one()]
    assert not any(temporary in v for v in row)
    # the same name twice is refused
    resp = b.post("/api/v1/operators", json={"username": "sam", "role": "fleet_viewer"},
                  headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "username_taken"

    resp = auth.browser().post("/api/v1/auth/login", json={"username": "sam", "password": temporary})
    assert resp.get_json()["data"]["state"] == "enrollment"


def test_last_admin_cannot_be_disabled_or_demoted(auth):
    b, dana, secret = _admin(auth)
    resp = _patch(auth, b, secret, dana, role="fleet_operator")
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "last_admin"

    lee, _ = auth.operator("lee")
    assert _patch(auth, b, secret, lee, state="disabled").status_code == 200
    # a disabled admin does not count
    resp = _patch(auth, b, secret, dana, role="fleet_viewer")
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "last_admin"
    assert _patch(auth, b, secret, lee, state="active").status_code == 200
    assert _patch(auth, b, secret, lee, role="fleet_viewer").status_code == 200
    resp = _patch(auth, b, secret, dana, role="fleet_operator")
    assert resp.status_code == 409

    assert _patch(auth, b, secret, lee, role="console_admin").status_code == 200
    resp = _patch(auth, b, secret, dana, role="fleet_operator")
    assert resp.status_code == 200
    with db.engine_of(auth.app).connect() as conn:
        admins = conn.execute(text("SELECT username FROM operators WHERE role = 'console_admin' "
                                   "AND state = 'active'")).scalars().all()
    assert admins == ["lee"]


def test_cannot_disable_oneself(auth):
    b, dana, secret = _admin(auth)
    lee, lee_secret = auth.operator("lee")
    other = auth.browser()
    auth.sign_in(other, "lee", lee_secret)
    # disabling someone else closes their sessions
    assert _patch(auth, b, secret, lee, state="disabled").status_code == 200
    assert other.get("/api/v1/account/sessions").status_code == 401
    assert _patch(auth, b, secret, lee, state="active").status_code == 200
    resp = _patch(auth, b, secret, dana, state="disabled")
    assert resp.status_code == 409
    assert resp.get_json()["error"]["code"] == "cannot_disable_self"
    assert b.get(f"/api/v1/operators/{dana}").get_json()["data"]["state"] == "active"


def test_reset_second_factor_needs_a_fresh_code(auth):
    b, _, secret = _admin(auth)
    sam, sam_secret = auth.operator("sam", role="fleet_viewer")
    s = auth.browser()
    auth.sign_in(s, "sam", sam_secret)
    path = f"/api/v1/operators/{sam}/reset-second-factor"
    resp = b.post(path)
    assert resp.status_code == 403 and resp.get_json()["error"]["code"] == "fresh_code_required"
    assert b.get(f"/api/v1/operators/{sam}").get_json()["data"]["second_factor_enrolled"] is True
    assert s.get("/api/v1/account/sessions").status_code == 200

    resp = b.post(path, headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["second_factor_enrolled"] is False
    assert s.get("/api/v1/account/sessions").status_code == 401
    resp = auth.browser().post("/api/v1/auth/login", json={"username": "sam", "password": "correct horse battery staple"})
    assert resp.get_json()["data"]["state"] == "enrollment"


def test_close_sessions_of_an_operator(auth):
    b, _, secret = _admin(auth)
    sam, sam_secret = auth.operator("sam", role="fleet_viewer")
    first, second = auth.browser(), auth.browser("10.0.0.7")
    auth.sign_in(first, "sam", sam_secret)
    auth.sign_in(second, "sam", sam_secret)
    assert b.get(f"/api/v1/operators/{sam}").get_json()["data"]["open_sessions"] == 2
    path = f"/api/v1/operators/{sam}/sessions"
    assert b.delete(path).status_code == 403
    resp = b.delete(path, headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 200 and resp.get_json()["data"]["closed"] == 2
    assert first.get("/api/v1/account/sessions").status_code == 401
    assert second.get("/api/v1/account/sessions").status_code == 401
    assert b.get("/api/v1/account/sessions").status_code == 200


def test_operator_role_cannot_reach_operators(auth):
    _, admin_secret = auth.operator("dana")
    for role in ("fleet_operator", "fleet_viewer"):
        oid, secret = auth.operator(f"op-{role}", role=role)
        b = auth.browser()
        auth.sign_in(b, f"op-{role}", secret)
        for method, path in (("GET", "/api/v1/operators"), ("GET", "/api/v1/operators/1"),
                             ("POST", "/api/v1/operators"), ("PATCH", "/api/v1/operators/1"),
                             ("POST", "/api/v1/operators/1/reset-second-factor"),
                             ("POST", "/api/v1/operators/1/reset-password"),
                             ("POST", "/api/v1/operators/1/unlock"), ("DELETE", "/api/v1/operators/1/sessions")):
            resp = b.open(path, method=method, json={"role": "console_admin"},
                          headers={"X-Fresh-Code": auth.fresh(secret)})
            assert resp.status_code == 403, (role, method, path)
            assert resp.get_json()["error"]["code"] == "forbidden"


def test_reset_password_shows_a_new_temporary_password(auth):
    b, _, secret = _admin(auth)
    sam, sam_secret = auth.operator("sam", role="fleet_viewer")
    s = auth.browser()
    auth.sign_in(s, "sam", sam_secret)
    resp = b.post(f"/api/v1/operators/{sam}/reset-password", headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 200
    temporary = resp.get_json()["data"]["temporary_password"]
    assert resp.get_json()["data"]["operator"]["must_change_password"] is True
    assert s.get("/api/v1/account/sessions").status_code == 401
    assert temporary not in b.get(f"/api/v1/operators/{sam}").get_data(as_text=True)
    other = auth.browser()
    assert other.post("/api/v1/auth/login", json={"username": "sam", "password": "correct horse battery staple"}
                      ).status_code == 401
    resp = other.post("/api/v1/auth/login", json={"username": "sam", "password": temporary})
    # the second factor stays: it is proven before a new password can be chosen
    assert resp.get_json()["data"]["state"] == "second_factor"
    resp = other.post("/api/v1/auth/enroll/password", json={"new_password": "sam chose this one"})
    assert resp.status_code == 401 and resp.get_json()["error"]["code"] == "not_enrolling"
    resp = other.post("/api/v1/auth/second-factor", json={"code": auth.fresh(sam_secret)})
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["state"] == "enrollment" and data["must_change_password"] is True
    assert other.get("/api/v1/account/sessions").status_code == 401
    resp = other.post("/api/v1/auth/enroll/password", json={"new_password": "sam chose this one"})
    assert resp.status_code == 200 and resp.get_json()["data"]["state"] == "active"
    assert other.get("/api/v1/account/sessions").status_code == 200


def test_create_with_a_scope_in_one_step(auth):
    b, _, secret = _admin(auth)
    scope = {"kind": "labels", "values": ["env:lab"]}
    resp = b.post("/api/v1/operators", json={"username": "sam", "role": "fleet_viewer", "scope": scope},
                  headers={"X-Fresh-Code": auth.fresh(secret)})
    assert resp.status_code == 201, resp.get_json()
    sam = resp.get_json()["data"]["operator"]["id"]
    assert resp.get_json()["data"]["operator"]["scope"] == scope
    assert b.get(f"/api/v1/operators/{sam}/scope").get_json()["data"]["values"] == ["env:lab"]
    listed = {o["username"]: o for o in b.get("/api/v1/operators").get_json()["data"]}
    assert listed["sam"]["scope"] == scope and listed["dana"]["scope"] is None
    created = [e for e in entries(auth.app) if e["action"] == "operator_created" and e["result"] == "ok"]
    assert created[-1]["details"]["scope"] == scope


def test_create_with_an_empty_scope_creates_nothing(auth):
    b, _, secret = _admin(auth)
    for scope, code in (({"kind": "labels", "values": []}, "scope_empty"), ({"kind": "teams"}, "invalid_scope"),
                        ({"kind": "instances", "values": [999]}, "invalid_scope")):
        resp = b.post("/api/v1/operators", json={"username": "sam", "role": "fleet_viewer", "scope": scope},
                      headers={"X-Fresh-Code": auth.fresh(secret)})
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == code
    assert "sam" not in {o["username"] for o in b.get("/api/v1/operators").get_json()["data"]}
    refused = [e for e in entries(auth.app) if e["action"] == "operator_created"]
    assert [e["result"] for e in refused] == ["refused"] * 3
