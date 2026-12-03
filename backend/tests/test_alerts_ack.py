"""Acknowledging an alert is an operator's act, audited, and closes nothing."""
import pytest
from sqlalchemy import text

from tests.support import audit as journal
from tests.support.alerts import alerts, execute, live, poll
from tests.support.inventory import sign_in_admin
from tests.support.posture import NOW, data, fleet_states, put_state, scoped_viewer
from ucm_console import db
from ucm_console.collector.scheduler import PERIOD

FAILED = data(**{"backup.last_outcome": "failed"})


@pytest.fixture
def world(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    fleet_states(fleet)
    put_state(fleet, 2, answer=FAILED)
    poll(fleet, 2, 3)
    return fleet


def test_acknowledge_keeps_the_alert_until_the_cause_clears(world, auth):
    admin = sign_in_admin(auth)
    [alert] = live(world, 2)
    resp = admin.browser.post(f"/api/v1/alerts/{alert['id']}/acknowledge")
    assert resp.status_code == 200 and resp.get_json()["data"]["state"] == "acknowledged"
    poll(world, 2, 4)
    [after] = alerts(world, 2)
    assert after["state"] == "acknowledged" and after["acknowledged_at"] >= NOW and after["acknowledged_by"]
    # acknowledged alerts stay in the list, not in the bell's count
    assert [a["state"] for a in admin.browser.get("/api/v1/alerts").get_json()["data"]["alerts"]] == ["acknowledged"]
    put_state(world, 2)
    poll(world, 2, 3)
    assert [a["state"] for a in alerts(world, 2)] == ["closed"]
    assert admin.browser.post(f"/api/v1/alerts/{alert['id']}/acknowledge").status_code == 409


def test_viewer_cannot_acknowledge(world, auth):
    viewer = scoped_viewer(auth, "vic", ["env:production"])
    [alert] = live(world, 2)
    assert viewer.post(f"/api/v1/alerts/{alert['id']}/acknowledge").status_code == 403
    assert live(world, 2)[0]["state"] == "open"


def test_operator_outside_the_scope_gets_a_404(world, auth):
    other = scoped_viewer(auth, "olga", ["env:lab"], role="fleet_operator")
    [alert] = live(world, 2)
    assert other.post(f"/api/v1/alerts/{alert['id']}/acknowledge").status_code == 404
    assert other.post("/api/v1/alerts/9999/acknowledge").status_code == 404
    assert live(world, 2)[0]["state"] == "open"


def test_unknown_and_hidden_alerts_are_audited_alike(world, auth):
    other = scoped_viewer(auth, "olga", ["env:lab"], role="fleet_operator")
    [alert] = live(world, 2)
    before = len(journal.entries(world))
    other.post(f"/api/v1/alerts/{alert['id']}/acknowledge")
    other.post("/api/v1/alerts/9999/acknowledge")
    written = journal.entries(world)[before:]
    assert [(e["action"], e["result"], e["details"]) for e in written] == [
        ("out_of_scope", "refused", {"action": "alerts.acknowledge", "known": True}),
        ("out_of_scope", "refused", {"action": "alerts.acknowledge", "known": False})]


def test_acknowledge_is_audited(world, auth):
    admin = sign_in_admin(auth)
    [alert] = live(world, 2)
    admin.browser.post(f"/api/v1/alerts/{alert['id']}/acknowledge")
    entry = [e for e in journal.entries(world) if e["action"] == "alert_acknowledged"][-1]
    assert entry["result"] == "ok" and entry["actor"] == str(live(world, 2)[0]["acknowledged_by"])
    assert entry["instance_id"] == "2" and entry["instance_name"] == "bravo-prod"
    assert entry["details"] == {"alert_id": alert["id"], "dimension": "backup", "nature": "backup_failed"}


def test_an_id_past_the_database_integer_is_unknown(world, auth):
    other = scoped_viewer(auth, "olga", ["env:lab"], role="fleet_operator")
    resp = other.post(f"/api/v1/alerts/{2**31}/acknowledge")
    assert resp.status_code == 404
    assert journal.entries(world)[-1]["details"] == {"action": "alerts.acknowledge", "known": False}


def test_acknowledged_alert_names_the_operator(world, auth):
    # the list and the answer carry the operator's display name; a removed operator leaves none
    operator = scoped_viewer(auth, "otto", ["env:production"], role="fleet_operator")
    [alert] = live(world, 2)
    answered = operator.post(f"/api/v1/alerts/{alert['id']}/acknowledge").get_json()["data"]
    with db.engine_of(world).connect() as conn:
        name = conn.execute(text("SELECT display_name FROM operators WHERE username = 'otto'")).scalar_one()
    assert name and answered["acknowledged_by_name"] == name
    [listed] = operator.get("/api/v1/alerts").get_json()["data"]["alerts"]
    assert listed["acknowledged_by_name"] == name
    viewer = scoped_viewer(auth, "vic", ["env:production"])
    assert viewer.get("/api/v1/alerts?state=all").get_json()["data"]["alerts"][0]["acknowledged_by_name"] == name
    execute(world, "DELETE FROM operators WHERE username = 'otto'")
    [orphan] = viewer.get("/api/v1/alerts").get_json()["data"]["alerts"]
    assert orphan["state"] == "acknowledged" and orphan["acknowledged_by_name"] is None
