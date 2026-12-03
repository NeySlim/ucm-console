"""An alert opens on three concordant reads of a cause and closes on three reads without it."""
import pytest

from tests.support.alerts import alerts, execute, live, poll
from tests.support.posture import NOW, data, fleet_states, put_state
from ucm_console import db
from ucm_console.alerts import lifecycle
from ucm_console.collector.scheduler import PERIOD

FAILED = data(**{"backup.last_outcome": "failed"})


@pytest.fixture
def world(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    fleet_states(fleet)
    return fleet


def test_opens_after_three_concordant_reads(world):
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 3)
    [alert] = live(world, 2)
    assert (alert["nature"], alert["severity"], alert["state"], alert["opened_at"]) == (
        "backup_failed", "action", "open", NOW)
    assert alert["concordant_reads"] == 3


def test_two_reads_open_nothing(world):
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 2)
    assert alerts(world) == []


def test_closes_itself_after_three_clear_reads(world):
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 3)
    put_state(world, 2)
    poll(world, 2, 2)
    assert len(live(world, 2)) == 1
    poll(world, 2)
    [alert] = alerts(world, 2)
    assert alert["state"] == "closed" and alert["closed_at"] == NOW


def test_flapping_neither_opens_nor_closes(world):
    for _ in range(4):
        put_state(world, 2, answer=FAILED)
        poll(world, 2, 2)
        put_state(world, 2)
        poll(world, 2)
    assert alerts(world) == []
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 3)
    for _ in range(4):
        put_state(world, 2)
        poll(world, 2, 2)
        put_state(world, 2, answer=FAILED)
        poll(world, 2)
    assert [a["state"] for a in alerts(world, 2)] == ["open"]


def test_one_live_alert_per_cause(world):
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 8)
    assert len(alerts(world, 2)) == 1


def test_returning_cause_opens_a_new_alert(world):
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 3)
    put_state(world, 2)
    poll(world, 2, 3)
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 2)
    assert [a["state"] for a in alerts(world, 2)] == ["closed"]
    poll(world, 2)
    assert [a["state"] for a in alerts(world, 2)] == ["closed", "open"]


def test_watch_cause_opens_a_watch_alert(world):
    # the console key ends in 9 days
    put_state(world, 2, key_days=9)
    poll(world, 2, 3)
    [alert] = live(world, 2)
    assert (alert["nature"], alert["severity"]) == ("key_expires_soon", "watch")


def test_watch_alert_closes_itself(world):
    put_state(world, 2, key_days=9)
    poll(world, 2, 3)
    put_state(world, 2)
    poll(world, 2, 3)
    assert [a["state"] for a in alerts(world, 2)] == ["closed"]


def test_severity_follows_the_cause_without_a_new_alert(world, auth):
    put_state(world, 2, key_days=9)
    poll(world, 2, 3)
    execute(world, "UPDATE alerts SET state = 'acknowledged', acknowledged_by = NULL, acknowledged_at = :n",
            {"n": NOW})
    auth.clock.advance(120)
    execute(world, "UPDATE causes SET verdict = 'action', last_seen_at = :n WHERE nature = 'key_expires_soon'",
            {"n": auth.clock.t})
    with db.engine_of(world).begin() as conn:
        lifecycle.step(conn, 2, auth.clock.t, {"link"})
    [alert] = alerts(world, 2)
    assert (alert["severity"], alert["severity_changed_at"], alert["state"]) == (
        "action", auth.clock.t, "acknowledged")


def test_version_one_build_behind_opens_nothing(world):
    # 3.4 against a current 3.5: a watch of the version dimension, outside the queue
    put_state(world, 2, answer=data(version="3.4"))
    poll(world, 2, 5)
    assert alerts(world) == []


def test_version_two_builds_behind_opens_an_action(world):
    put_state(world, 2, answer=data(version="3.3"))
    poll(world, 2, 3)
    assert [(a["nature"], a["severity"]) for a in live(world, 2)] == [("version_behind", "action")]


def test_a_dimension_not_read_closes_nothing(world):
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 3)
    # the backup block is unreadable: the cause stays, unknown
    put_state(world, 2, answer=data(**{"backup.scheduled": "maybe"}))
    poll(world, 2, 5)
    assert [a["state"] for a in alerts(world, 2)] == ["open"]


def test_unread_reads_count_neither_way_once_the_cause_is_closed(world):
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 3)
    put_state(world, 2)
    poll(world, 2)
    # the clean read closed the cause; the two unread reads that follow are not absences
    put_state(world, 2, answer=data(**{"backup.scheduled": "maybe"}))
    poll(world, 2, 2)
    assert [a["state"] for a in alerts(world, 2)] == ["open"]
    put_state(world, 2)
    poll(world, 2, 2)
    assert [a["state"] for a in alerts(world, 2)] == ["closed"]


def test_a_cause_seen_in_a_dimension_not_read_counts_no_presence(world):
    # the console key ends in 9 days, but the TLS certificate of the link was not read
    put_state(world, 2, key_days=9, certificate_days=None)
    poll(world, 2, 4)
    assert alerts(world, 2) == []
    put_state(world, 2, key_days=9)
    poll(world, 2, 3)
    assert [(a["nature"], a["concordant_reads"]) for a in live(world, 2)] == [("key_expires_soon", 3)]


def test_alert_carries_its_severity_in_list_and_count(world, auth):
    from tests.support.inventory import sign_in_admin

    put_state(world, 2, answer=FAILED, key_days=9)
    poll(world, 2, 3)
    admin = sign_in_admin(auth)
    listed = admin.browser.get("/api/v1/alerts").get_json()["data"]["alerts"]
    assert sorted((a["nature"], a["severity"]) for a in listed) == [
        ("backup_failed", "action"), ("key_expires_soon", "watch")]
    assert admin.browser.get("/api/v1/alerts/count").get_json()["data"] == {
        "total": 2, "by_severity": {"action": 1, "watch": 1}}


def test_alerts_step_after_the_posture_records_its_causes():
    from ucm_console.alerts.hook import step_alerts
    from ucm_console.collector import hooks
    from ucm_console.posture.hook import record_causes

    assert hooks._CALLBACKS.index(record_causes) < hooks._CALLBACKS.index(step_alerts)
