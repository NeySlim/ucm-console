"""GET /auth/session serves the operator's scope and the labels the shell offers to narrow it (docs/API.md)."""
from tests.support.auth import PASSWORD


def _session(auth, name, role, scope=None):
    _, admin_secret = auth.operator(f"adm-{name}")
    admin = auth.browser()
    auth.sign_in(admin, f"adm-{name}", admin_secret)
    oid, secret = auth.operator(name, role=role)
    if scope is not None:
        resp = admin.put(f"/api/v1/operators/{oid}/scope", json=scope, headers={"X-Fresh-Code": auth.fresh(admin_secret)})
        assert resp.status_code == 200, resp.get_json()
    b = auth.browser("10.0.0.7")
    auth.sign_in(b, name, secret)
    return b.get("/api/v1/auth/session").get_json()["data"]


def test_admin_sees_the_whole_fleet_and_every_carried_label(auth, fleet):
    data = _session(auth, "root", "console_admin")
    assert data["scope"] == {"whole_fleet": True, "instances": 5, "labels": [
        {"name": "client:acme", "instances": 2}, {"name": "env:lab", "instances": 1},
        {"name": "env:production", "instances": 2}, {"name": "env:staging", "instances": 1}]}


def test_viewer_of_the_whole_fleet(auth, fleet):
    data = _session(auth, "vera", "fleet_viewer", {"kind": "all"})
    assert data["scope"]["whole_fleet"] is True and data["scope"]["instances"] == 5


def test_operator_bounded_to_its_labels(auth, fleet):
    data = _session(auth, "otto", "fleet_operator", {"kind": "labels", "values": ["client:acme"]})
    # instances 2 and 4: the label of its scope, counted on them; nothing of the others
    assert data["scope"] == {"whole_fleet": False, "instances": 2, "labels": [{"name": "client:acme", "instances": 2}]}


def test_operator_bounded_to_instances_has_no_label_to_choose(auth, fleet):
    data = _session(auth, "ida", "fleet_viewer", {"kind": "instances", "values": [1, 3]})
    assert data["scope"] == {"whole_fleet": False, "instances": 2, "labels": []}


def test_operator_without_scope_sees_nothing(auth, fleet):
    data = _session(auth, "nemo", "fleet_viewer")
    assert data["scope"] == {"whole_fleet": False, "instances": 0, "labels": []}


def test_no_scope_before_the_session_is_active(auth, fleet):
    b = auth.browser()
    assert "scope" not in b.get("/api/v1/auth/session").get_json()["data"]


def test_no_scope_while_the_second_factor_is_pending(auth, fleet):
    auth.operator("pat", role="fleet_viewer")
    b = auth.browser()
    resp = b.post("/api/v1/auth/login", json={"username": "pat", "password": PASSWORD})
    assert resp.get_json()["data"]["state"] == "second_factor"
    data = b.get("/api/v1/auth/session").get_json()["data"]
    # a password alone proves nothing: the scope, like the operator, waits for the second factor
    assert data["state"] == "second_factor" and "scope" not in data and "operator" not in data
