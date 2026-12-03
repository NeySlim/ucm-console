"""Routes of the alerts: filters, the count on the caller's scope, and the leak probe."""
import pytest

from tests.support.alerts import execute, poll
from tests.support.inventory import sign_in_admin
from tests.support.posture import NOW, data, fleet_states, put_state, scoped_viewer
from tests.support.scope_probe import assert_no_leak
from ucm_console.collector.scheduler import PERIOD
from ucm_console.policy import declaration_of

DAY = 86400
FAILED = data(**{"backup.last_outcome": "failed"})


@pytest.fixture
def world(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    fleet_states(fleet)
    # production: an action (2) and a watch (1); outside it: an action (3) and a watch (4)
    put_state(fleet, 2, answer=FAILED)
    put_state(fleet, 1, key_days=9)
    put_state(fleet, 3, answer=FAILED)
    put_state(fleet, 4, key_days=9)
    for ident in (1, 2, 3, 4):
        poll(fleet, ident, 3)
    return fleet


def _get(browser, path):
    resp = browser.get(path)
    assert resp.status_code == 200, path
    return resp.get_json()["data"]


def test_open_and_thirty_day_filters(world, auth):
    admin = sign_in_admin(auth)
    # alert of instance 3 closed 10 days ago, of instance 4 closed 40 days ago
    for ident, age in ((3, 10), (4, 40)):
        execute(world, "UPDATE alerts SET state = 'closed', closed_at = :t WHERE instance_id = :i",
                {"t": NOW - age * DAY, "i": ident})
    names = lambda body: sorted(a["instance_id"] for a in body["alerts"])  # noqa: E731
    assert names(_get(admin.browser, "/api/v1/alerts")) == [1, 2]
    assert names(_get(admin.browser, "/api/v1/alerts?state=open&days=90")) == [1, 2]
    assert names(_get(admin.browser, "/api/v1/alerts?state=all")) == [1, 2, 3]
    assert names(_get(admin.browser, "/api/v1/alerts?state=all&days=60")) == [1, 2, 3, 4]
    assert names(_get(admin.browser, "/api/v1/alerts?state=all&days=5")) == [1, 2]
    # a superscript or another script's digit is not a number of days
    for bad in ("state=none", "days=0", "days=abc", "days=9999", "days=%C2%B2", "days=%D9%A3"):
        assert admin.browser.get(f"/api/v1/alerts?{bad}").status_code == 400, bad


def test_count_is_scoped(world, auth):
    admin = sign_in_admin(auth)
    assert _get(admin.browser, "/api/v1/alerts/count") == {"total": 4, "by_severity": {"action": 2, "watch": 2}}
    viewer = scoped_viewer(auth, "vic", ["env:production"])
    assert _get(viewer, "/api/v1/alerts/count") == {"total": 2, "by_severity": {"action": 1, "watch": 1}}
    assert sorted(a["instance_id"] for a in _get(viewer, "/api/v1/alerts")["alerts"]) == [1, 2]
    assert _get(viewer, "/api/v1/alerts?scope=env:lab")["alerts"] == []
    assert _get(viewer, "/api/v1/alerts/count?scope=env:lab")["total"] == 0
    assert _get(admin.browser, "/api/v1/alerts/count?scope=env:lab")["total"] == 1


@pytest.mark.parametrize("label", ["env:production", "client:acme"])
@pytest.mark.parametrize("role", ["fleet_viewer", "fleet_operator"])
def test_no_leak_on_each_route(world, label, role):
    client = world.test_client()
    reached = {r.rule for r in world.url_map.iter_rules() if r.endpoint.startswith("alerts.")
               and declaration_of(world.view_functions[r.endpoint]).role == "fleet_viewer"}
    assert reached == {"/api/v1/alerts", "/api/v1/alerts/count"}
    assert_no_leak(client, "/api/v1/alerts?state=all", label=label, role=role)
    assert_no_leak(client, "/api/v1/alerts/count", label=label, role=role, not_counts=("total", "by_severity"))
