"""GET /aggregates: a range of days, the instance filter, and the scope."""
import pytest

from tests.support import audit as journal
from tests.support.aggregates import put
from tests.support.inventory import sign_in_admin
from tests.support.posture import scoped_viewer
from tests.support.scope_probe import assert_no_leak

DAYS = ("2027-01-10", "2027-01-11", "2027-01-12", "2027-01-13")


@pytest.fixture
def filled(auth, fleet):
    auth.clock.t = 1_800_000_000
    for ident in (1, 2, 3):
        for day in DAYS:
            put(fleet, ident, day, version="3.5", on_current_version=1, backup_in_objective=1, backup_age_hours=3,
                objective_hours=168, availability="ok", backup="ok")
    return fleet


def test_range_query(auth, filled):
    admin = sign_in_admin(auth)
    body = admin.browser.get("/api/v1/aggregates?instance=2&from=2027-01-11&to=2027-01-12").get_json()["data"]
    assert [(r["instance_id"], r["day"]) for r in body["aggregates"]] == [(2, "2027-01-11"), (2, "2027-01-12")]
    row = body["aggregates"][0]
    assert row["on_current_version"] is True and row["verdicts"]["backup"] == "ok" and row["objective_hours"] == 168
    every = admin.browser.get("/api/v1/aggregates?from=2027-01-13&to=2027-01-13").get_json()["data"]["aggregates"]
    assert [r["instance_id"] for r in every] == [1, 2, 3]
    for bad in ("from=2027-01-12&to=2027-01-11", "from=yesterday", "to=2027-13-40", "from=2025-01-01&to=2027-01-13"):
        assert admin.browser.get(f"/api/v1/aggregates?{bad}").status_code == 400, bad
    assert admin.browser.get("/api/v1/aggregates?instance=999").status_code == 404
    # only ASCII digits name an instance
    for bad in ("%C2%B2", "%D9%A2", "abc", "-1"):
        resp = admin.browser.get(f"/api/v1/aggregates?instance={bad}")
        assert (resp.status_code, resp.get_json()["error"]["code"]) == (400, "invalid_instance"), bad


def test_scope_hides_other_instances(auth, filled):
    viewer = scoped_viewer(auth, "vic", ["env:production"])
    got = viewer.get("/api/v1/aggregates?from=2027-01-10&to=2027-01-13").get_json()["data"]["aggregates"]
    assert {r["instance_id"] for r in got} == {1, 2}
    assert viewer.get("/api/v1/aggregates?instance=3&from=2027-01-10&to=2027-01-13").status_code == 404
    assert viewer.get("/api/v1/aggregates?instance=999").status_code == 404


def test_hidden_and_unknown_instances_are_audited_alike(auth, filled):
    viewer = scoped_viewer(auth, "vic", ["env:production"])
    before = len(journal.entries(filled))
    viewer.get("/api/v1/aggregates?instance=3")
    viewer.get("/api/v1/aggregates?instance=999")
    written = journal.entries(filled)[before:]
    assert [(e["action"], e["result"], e["instance_id"], e["details"]) for e in written] == [
        ("out_of_scope", "refused", "3", {"action": "fleet.read", "known": True}),
        ("out_of_scope", "refused", "999", {"action": "fleet.read", "known": False})]


@pytest.mark.parametrize("label", ["env:production", "client:acme"])
@pytest.mark.parametrize("role", ["fleet_viewer", "fleet_operator"])
def test_no_leak_on_each_route(filled, label, role):
    client = filled.test_client()
    path = "/api/v1/aggregates?from=2027-01-10&to=2027-01-13"
    assert_no_leak(client, path, label=label, role=role, not_counts=("aggregates",))
    if label == "env:production":
        assert_no_leak(client, path + "&instance=1", label=label, role=role, not_counts=("aggregates",))
