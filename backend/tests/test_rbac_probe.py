"""The leak probe that every fleet route goes through: it must catch a route that shows what is outside the scope."""
import pytest
from flask import g

from tests.support.fleet import FLEET
from tests.support.scope_probe import assert_no_leak
from ucm_console import policy
from ucm_console.http import ok
from ucm_console.rbac import visible_instances

FAULTY = {
    "names": lambda: ok([{"name": name} for _, name, _, _ in FLEET]),
    "addresses": lambda: ok({"links": [url for _, _, url, _ in FLEET]}),
    "ids": lambda: ok({"instance_ids": [i for i, _, _, _ in FLEET]}),
    "instance_list": lambda: ok({"instances": [i for i, _, _, _ in FLEET]}),
    "nested_ids": lambda: ok({"rows": [{"id": i} for i, _, _, _ in FLEET]}),
    "total": lambda: ok({"items": [], "total": len(FLEET)}),
    "count": lambda: ok({"instances": {"answering": 2, "total": len(FLEET)}}),
    "csv": lambda: ("id,name\n1,alpha-prod\n3,charlie-lab\n", 200, {"Content-Type": "text/csv"}),
}


def _scoped():
    ids = visible_instances(g.operator)
    return ok({"instances": [{"id": i} for i in ids], "total": len(ids)})


def _add(app, name, view):
    app.add_url_rule(f"/api/v1/test-probe/{name}", f"probe_{name}",
                     policy.policy(action=f"test.probe.{name}", role="fleet_viewer", scope="fleet")(view))


@pytest.fixture
def probed(fleet):
    for name, view in FAULTY.items():
        _add(fleet, name, view)
    _add(fleet, "scoped", _scoped)
    return fleet


@pytest.mark.parametrize("name", sorted(FAULTY))
def test_probe_catches_a_leaking_route(probed, name):
    client = probed.test_client()
    with pytest.raises(AssertionError, match="outside the scope"):
        assert_no_leak(client, f"/api/v1/test-probe/{name}", label="env:production")


def test_probe_passes_a_scoped_route(probed):
    client = probed.test_client()
    for label in ("env:production", "env:lab", "client:acme", None):
        assert_no_leak(client, "/api/v1/test-probe/scoped", label=label)
    # the probe leaves the app as it found it: no operator for a client without one
    assert client.get("/api/v1/test-probe/scoped").status_code == 401


def test_probe_refuses_a_route_it_cannot_judge(probed):
    client = probed.test_client()
    with pytest.raises(AssertionError, match="answered 404"):
        assert_no_leak(client, "/api/v1/test-probe/nowhere")
