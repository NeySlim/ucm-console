import pytest

from tests.support.audit import rows as audit_rows
from tests.support.operators import as_operator
from ucm_console import policy, settings
from ucm_console.audit import chain

NETWORKS = "access.allowed_networks"


@pytest.fixture
def admin(app):
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "10.0.0.5"
    return as_operator(client, "console_admin")


@pytest.fixture
def fresh_code(app):
    policy.set_fresh_code_checker(app, lambda operator, decl: True)


@pytest.fixture
def probe_int(monkeypatch):
    monkeypatch.setitem(settings.REGISTRY, "probe.period", settings.Definition("probe.period", "int", 60, (10, 3600)))


def _stored(app, key):
    with app.app_context():
        return settings.get(key)


def test_unknown_key_and_out_of_bounds_are_refused(app, admin, fresh_code, probe_int):
    resp = admin.put("/api/v1/settings", json={"no.such.key": 1})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "unknown_setting"

    for value in (9, 3601, "60", True, None):
        resp = admin.put("/api/v1/settings", json={"probe.period": value})
        assert resp.status_code == 400, value
        assert resp.get_json()["error"]["code"] == "invalid_setting"
    assert _stored(app, "probe.period") == 60

    for value in (["not-a-network"], "10.0.0.0/8", ["10.0.0.0/8"] * 300):
        resp = admin.put("/api/v1/settings", json={NETWORKS: value})
        assert resp.status_code == 400, value
    # a refused body changes nothing, even its valid part
    resp = admin.put("/api/v1/settings", json={"probe.period": 120, "no.such.key": 1})
    assert resp.status_code == 400
    assert _stored(app, "probe.period") == 60

    resp = admin.put("/api/v1/settings", json={"probe.period": 120})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["probe.period"] == 120
    assert _stored(app, "probe.period") == 120


def test_access_list_cannot_lock_the_caller_out(app, admin, fresh_code):
    resp = admin.put("/api/v1/settings", json={NETWORKS: ["192.168.0.0/24"]})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "would_lock_out"
    assert _stored(app, NETWORKS) == []

    resp = admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8", "192.168.0.0/24"]})
    assert resp.status_code == 200
    assert _stored(app, NETWORKS) == ["10.0.0.0/8", "192.168.0.0/24"]

    entries = [chain.from_row(r) for r in audit_rows(app)]
    done = [e for e in entries if e["action"] == "settings_changed" and e["result"] == "ok"]
    assert done[-1]["details"] == {"before": {NETWORKS: []}, "after": {NETWORKS: ["10.0.0.0/8", "192.168.0.0/24"]}}
    assert any(e["result"] == "refused" for e in entries if e["action"] == "settings_changed")


def test_fresh_code_route_is_refused_until_a_checker_exists(app, admin):
    # the authentication package installs one: take it away to see the policy alone
    policy.set_fresh_code_checker(app, None)
    assert admin.get("/api/v1/settings").status_code == 200
    resp = admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]})
    assert resp.status_code == 403
    assert resp.get_json()["error"]["code"] == "fresh_code_unavailable"
    assert _stored(app, NETWORKS) == []

    policy.set_fresh_code_checker(app, lambda operator, decl: False)
    resp = admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]})
    assert resp.status_code == 403
    assert resp.get_json()["error"]["code"] == "fresh_code_required"
    assert _stored(app, NETWORKS) == []

    policy.set_fresh_code_checker(app, lambda operator, decl: True)
    assert admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]}).status_code == 200


def test_settings_need_console_admin(app):
    client = app.test_client()
    for role in ("fleet_viewer", "fleet_operator"):
        as_operator(client, role)
        assert client.get("/api/v1/settings").status_code == 403
