from sqlalchemy import text

from ucm_console import db

NETWORKS = "access.allowed_networks"


def _count(auth):
    with db.engine_of(auth.app).connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM operators")).scalar()


def test_refused_code_changes_nothing(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    auth.clock.advance(30)
    wrong = "000000" if auth.code(secret) != "000000" else "111111"
    for headers in ({}, {"X-Fresh-Code": wrong}, {"X-Fresh-Code": "not a code"}):
        resp = b.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]}, headers=headers)
        assert resp.status_code == 403
        assert resp.get_json()["error"]["code"] == "fresh_code_required"
        resp = b.post("/api/v1/operators", json={"username": "sam", "role": "fleet_viewer"}, headers=headers)
        assert resp.status_code == 403
    assert b.get("/api/v1/settings").get_json()["data"][NETWORKS] == []
    assert _count(auth) == 1


def test_code_is_spent_by_the_step_up(auth):
    _, secret = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    code = auth.fresh(secret)
    resp = b.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]}, headers={"X-Fresh-Code": code})
    assert resp.status_code == 200
    resp = b.put("/api/v1/settings", json={NETWORKS: []}, headers={"X-Fresh-Code": code})
    assert resp.status_code == 403
    assert b.get("/api/v1/settings").get_json()["data"][NETWORKS] == ["10.0.0.0/8"]
    # nor does it open a sign-in
    other = auth.browser()
    other.post("/api/v1/auth/login", json={"username": "dana", "password": "correct horse battery staple"})
    assert other.post("/api/v1/auth/second-factor", json={"code": code}).status_code == 401
