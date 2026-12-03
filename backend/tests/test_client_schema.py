"""The answers of an instance checked against the union of the answers UCM recorded."""
import copy

import pytest

from tests.support.fake_instance import verify_answer
from ucm_console.instance_client import InstanceError, Target, Trust, schema

# fake_instance, loopback_seam, seam_client
pytest_plugins = ("tests.support.loopback",)

CASES = schema.STATE_CASES


def state(case="system_instance"):
    return copy.deepcopy(schema.load(case)["response"])


def _pinned(fake):
    return Target("https://a.instance.test", Trust("pin", pin=fake.certificate.spki_sha256), fake.api_key)


def test_added_field_passes(fake_instance, seam_client):
    data = state("system_instance_ha")
    data["new_block"] = {"anything": [1, 2]}
    data["health"]["checks"]["redis"] = {"status": "ok"}
    data["mode"]["nodes"][0]["region"] = "eu"
    assert schema.STATE.errors(data) == []
    fake_instance.respond(set={"later_field": True})
    assert seam_client.read_state(_pinned(fake_instance)).data["later_field"] is True


@pytest.mark.parametrize("path", ["version", "health.status", "cas.total", "mode.ha", "fips.active",
                                  "health.checks.database"])
def test_missing_field_is_a_schema_error(path, fake_instance, seam_client):
    data = state()
    *parents, last = path.split(".")
    node = data
    for part in parents:
        node = node[part]
    node.pop(last)
    assert schema.STATE.errors(data)
    retyped = state()
    target = retyped
    for part in parents:
        target = target[part]
    target[last] = [] if not isinstance(target[last], list) else "x"
    assert schema.STATE.errors(retyped)
    fake_instance.respond(drop=("fips",))
    with pytest.raises(InstanceError) as err:
        seam_client.read_state(_pinned(fake_instance))
    assert err.value.code == "schema" and "fips" in err.value.detail


def test_contract_copies_match_their_source_digest():
    recorded = schema.source_digests()
    on_disk = sorted(p.name for p in schema.CONTRACTS.glob("*.json"))
    assert sorted(recorded) == on_disk
    for name, digest in recorded.items():
        assert schema.file_digest(name) == digest, name
    first = (schema.CONTRACTS / "SOURCE").read_text(encoding="utf-8").splitlines()[0]
    assert "commit 41aa3fea2e07aa3a8d209abadfa73e1574dd5c46" in first


@pytest.mark.parametrize("case", CASES)
def test_each_recorded_case_is_accepted(case, fake_instance, seam_client):
    assert schema.STATE.errors(state(case)) == []
    fake_instance.case = case
    assert seam_client.read_state(_pinned(fake_instance)).data == state(case)


def test_ha_with_database_down_is_accepted():
    data = state("system_instance_ha")
    for name in ("instance_id", "update_channel", "cas", "update", "backup"):
        data[name] = None
    data["mode"]["nodes"] = None
    data["health"]["status"] = "degraded"
    data["health"]["checks"]["database"] = {"status": "error", "message": "Database connection failed"}
    data["health"]["checks"]["cluster"] = {"status": "error", "message": "Cluster registry not read"}
    assert schema.STATE.errors(data) == []


def test_field_of_one_case_only_is_optional():
    single = state("system_instance")
    assert "cluster" not in single["health"]["checks"]
    assert "message" not in single["health"]["checks"]["database"]
    assert schema.STATE.errors(single) == []
    # present, it keeps the type its case gave it
    single["health"]["checks"]["cluster"] = "ok"
    assert schema.STATE.errors(single)
    down = state("system_instance_database_down")
    down["health"]["checks"]["database"]["message"] = 42
    assert schema.STATE.errors(down)


@pytest.mark.parametrize("path", ["version", "health", "schema_version", "fips", "mode.ha", "install.family"])
def test_null_where_no_case_has_null_is_a_schema_error(path):
    data = state()
    *parents, last = path.split(".")
    node = data
    for part in parents:
        node = node[part]
    node[last] = None
    assert schema.STATE.errors(data), path


def test_received_object_is_compared_with_the_case_that_holds_one():
    data = state("system_instance_database_down")
    data["cas"] = {"total": 1}
    assert any("cas.active" in e for e in schema.STATE.errors(data))


def test_verify_without_api_key_block_is_the_legacy_generation(fake_instance, seam_client):
    legacy = verify_answer("legacy")
    assert "api_key" not in legacy and "ca_scopes" not in legacy
    assert schema.VERIFY_LEGACY.errors(legacy) == []
    assert schema.VERIFY_RECENT.errors(legacy)
    fake_instance.generation = "legacy"
    info = seam_client.verify_key(_pinned(fake_instance))
    assert info.generation == "legacy" and info.key_id is None and info.scopes == ("read:instance",)
    fake_instance.generation = "recent"
    info = seam_client.verify_key(_pinned(fake_instance))
    assert info.generation == "recent" and info.key_id == fake_instance.key_id


def test_recent_verify_must_hold_its_block_entire():
    broken = verify_answer("recent")
    del broken["api_key"]["id"]
    assert schema.VERIFY_RECENT.errors(broken)


DOCUMENTED = [("state", p) for p in schema.STATE_NULLABLE] + [("verify", p) for p in schema.VERIFY_NULLABLE] \
    + [("row", p) for p in schema.KEY_ROW_NULLABLE]


@pytest.mark.parametrize("kind,path", DOCUMENTED, ids=[f"{k}:{p}" for k, p in DOCUMENTED])
def test_documented_nullable_leaf_may_be_null(kind, path):
    if kind == "state":
        data, shape = state("system_instance_ha_maintenance"), schema.STATE
    elif kind == "verify":
        data, shape = verify_answer("recent"), schema.VERIFY_RECENT
    else:
        data, shape = copy.deepcopy(schema.load("account_apikey")["response"]), schema.KEY_ROW
    nodes = [data]
    for part in path.split("."):
        if part.endswith("[]"):
            nodes = [item for n in nodes for item in n[part[:-2]]]
        else:
            last = part
            parents, nodes = nodes, [n[part] for n in nodes]
    for parent in parents:
        parent[last] = None
    assert shape.errors(data) == []


def test_nothing_else_is_nullable():
    shape = schema.STATE
    assert "null" not in shape.at("cas.total").types
    assert "null" not in shape.at("mode.nodes[].node_id").types
    assert "null" not in shape.at("health.maintenance.phase").types


def test_null_only_leaf_takes_its_type():
    data = state("system_instance_ha_maintenance")
    data["health"]["maintenance"]["restored_at"] = "2026-11-26T10:01:00Z"
    assert schema.STATE.errors(data) == []
    data["health"]["maintenance"]["restored_at"] = 5
    assert schema.STATE.errors(data)
    answer = verify_answer("recent")
    answer["user"]["custom_role_name"] = "Auditors"
    assert schema.VERIFY_RECENT.errors(answer) == []


# Leaves UCM may send null or a value, though its recorded cases hold only one of the two
# (models/cluster.py, services/cluster_maintenance.py, services/instance_state.py, auth/key_scopes.py).
BOTH_WAYS = [
    ("state", "mode.nodes[].version", "3.5"),
    ("state", "health.maintenance.restored_at", "2026-11-26T10:01:00Z"),
    ("state", "update.available", True),
    ("verify", "api_key.expires_at", "2027-11-26T10:00:00Z"),
    ("verify", "user.custom_role_name", "Auditors"),
]


def _set_leaf(data, path, value):
    nodes = [data]
    *parents, last = path.split(".")
    for part in parents:
        if part.endswith("[]"):
            nodes = [item for n in nodes for item in n[part[:-2]]]
        else:
            nodes = [n[part] for n in nodes]
    if last.endswith("[]"):
        raise ValueError(path)
    assert nodes
    for node in nodes:
        node[last] = value


@pytest.mark.parametrize("kind,path,value", BOTH_WAYS, ids=[p for _, p, _ in BOTH_WAYS])
def test_leaf_ucm_sends_null_or_a_value(kind, path, value):
    for given in (None, value):
        if kind == "state":
            data, shape = state("system_instance_ha_maintenance"), schema.STATE
        else:
            data, shape = verify_answer("recent"), schema.VERIFY_RECENT
        _set_leaf(data, path, given)
        assert shape.errors(data) == [], (path, given)
