"""Every route of the inventory through the leak probe; the ones it cannot judge are closed to a scoped role."""
import pytest

from tests.support.scope_probe import assert_no_leak
from ucm_console.policy import declaration_of

READ_ROUTES = ("/api/v1/instances", "/api/v1/instances/1", "/api/v1/instances/2", "/api/v1/instances/export.csv",
               "/api/v1/labels")


def _inventory_rules(app):
    return [r for r in app.url_map.iter_rules() if r.endpoint.startswith("inventory.")]


@pytest.mark.parametrize("label", ["env:production", "client:acme"])
@pytest.mark.parametrize("role", ["fleet_viewer", "fleet_operator"])
def test_no_leak_on_each_route(fleet, label, role):
    client = fleet.test_client()
    # every route a scoped role reaches is probed; the probe's label holds instances 1 and 2, or 2 and 4
    reached = {r.rule for r in _inventory_rules(fleet)
               if declaration_of(fleet.view_functions[r.endpoint]).role in ("fleet_viewer", "fleet_operator")}
    assert reached == {"/api/v1/instances", "/api/v1/instances/<int:instance_id>", "/api/v1/instances/export.csv",
                       "/api/v1/labels"}
    for path in READ_ROUTES:
        if path.endswith("/1") and label == "client:acme":
            continue
        assert_no_leak(client, path, label=label, role=role)


def test_hidden_instance_answers_as_unknown(auth, fleet):
    _, secret = auth.operator("dana")
    admin = auth.browser()
    auth.sign_in(admin, "dana", secret)
    oid, vic = auth.operator("vic", role="fleet_viewer")
    admin.put(f"/api/v1/operators/{oid}/scope", json={"kind": "labels", "values": ["env:production"]},
              headers={"X-Fresh-Code": auth.fresh(secret)})
    viewer = auth.browser("10.0.0.9")
    auth.sign_in(viewer, "vic", vic)
    hidden, unknown = viewer.get("/api/v1/instances/3"), viewer.get("/api/v1/instances/999")
    assert hidden.status_code == unknown.status_code == 404
    assert hidden.get_json() == unknown.get_json()
    assert [label["name"] for label in viewer.get("/api/v1/labels").get_json()["data"]["labels"]] == [
        "client:acme", "env:production"]


def test_writes_are_closed_to_scoped_roles(auth, fleet):
    for role in ("fleet_viewer", "fleet_operator"):
        _, secret = auth.operator(role.replace("_", "-"), role=role)
        b = auth.browser()
        auth.sign_in(b, role.replace("_", "-"), secret)
        code = {"X-Fresh-Code": auth.fresh(secret)}
        for method, path in (("POST", "/api/v1/instances/probe"), ("POST", "/api/v1/instances"),
                             ("PATCH", "/api/v1/instances/1"), ("PUT", "/api/v1/instances/1/key"),
                             ("POST", "/api/v1/instances/1/trust"), ("POST", "/api/v1/instances/1/identity"),
                             ("DELETE", "/api/v1/instances/1"), ("POST", "/api/v1/labels"),
                             ("PATCH", "/api/v1/labels/env:lab"), ("DELETE", "/api/v1/labels/env:lab")):
            resp = b.open(path, method=method, json={}, headers=code)
            assert (resp.status_code, resp.get_json()["error"]["code"]) == (403, "forbidden"), (role, method, path)
