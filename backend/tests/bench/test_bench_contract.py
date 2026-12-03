"""The state route of each supported UCM matches the contract the console reads; a 3.0 has no such route."""
import pytest

from ucm_console.instance_client import PINNED, InstanceError, Target, Trust, errors, schema
from ucm_console.instance_client.client import STATE_PATH
from ucm_console.inventory.enroll import is_instance_id

SUPPORTED = ["old", "stable", "pg", "ha", "next"]


@pytest.mark.parametrize("name", SUPPORTED)
def test_state_answer_matches_the_contract(bench, name):
    inst = bench.instance(name)
    data = bench.client.read_state(bench.target(name, "instance")).data
    assert schema.STATE.errors(data) == []
    assert data["schema_version"] == schema.SCHEMA_VERSION
    assert is_instance_id(data["instance_id"])
    assert data["health"]["status"] == "ok", data["health"]
    assert data["mode"]["ha"] is inst["balancer"]
    assert data["database"]["engine"].startswith("postgres" if inst["database"] == "postgres" else "sqlite")
    if bench.published_version(name):
        assert str(data["version"]).startswith(bench.published_version(name))
    # what the seed made through the API is what the state reports
    assert data["backup"]["scheduled"] is True
    assert data["cas"]["total"] >= 1 and data["cas"]["active"] >= 1


def test_ha_state_lists_two_nodes(bench):
    data = bench.client.read_state(bench.target("ha", "instance")).data
    nodes = data["mode"]["nodes"]
    assert sorted(n["node_id"] for n in nodes) == ["ha-1", "ha-2"]
    assert not any(n["stale"] or n["stopped"] for n in nodes), nodes
    assert sum(1 for n in nodes if n["leader"]) == 1
    assert data["mode"]["node_id"] in ("ha-1", "ha-2")


def test_ucm_3_0_gives_the_no_route_diagnostic(bench, sent):
    url = bench.url("legacy")
    pin = bench.client.probe(url).spki_sha256     # sends nothing
    target = Target(url, Trust(PINNED, pin=pin), bench.key("legacy", "read"))
    with pytest.raises(InstanceError) as caught:
        bench.client.read_state(target)
    assert caught.value.code == errors.NO_ROUTE
    assert caught.value.params["status"] == 404
    # the key left once, to the state route, and nothing followed
    assert sent == [("GET", STATE_PATH)]
