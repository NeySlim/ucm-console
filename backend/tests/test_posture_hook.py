"""The posture registers on the collector: each written poll records the instance's causes."""
from sqlalchemy import text

from tests.support.collector import poll
from tests.support.posture import NOW, fleet_states, record
from ucm_console import db
from ucm_console.collector.scheduler import PERIOD
from ucm_console.posture import reading

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def test_a_poll_records_the_causes(admin, fake_instance, enrolled, collector):
    poll(collector, enrolled)
    with db.engine_of(admin.env.app).connect() as conn:
        found = conn.execute(text("SELECT dimension, nature, verdict FROM causes WHERE instance_id = :i "
                                  "AND closed_at IS NULL ORDER BY dimension, nature"), {"i": enrolled}).all()
    # the recorded answer holds a CA within 90 days
    assert ("expiry", "ca_expiring_critical", "action") in [tuple(r) for r in found]


def test_current_versions_are_read_once_per_round(app, auth, fleet, monkeypatch):
    auth.clock.t = NOW
    auth.set(PERIOD, 60)
    fleet_states(fleet)
    original, calls = reading.current, []

    def counted(conn):
        calls.append(1)
        return original(conn)

    monkeypatch.setattr(reading, "current", counted)
    for ident in (1, 2, 3, 4, 5):
        record(fleet, ident)
    assert len(calls) == 1
    # the next round reads them again
    auth.clock.advance(60)
    record(fleet, 1)
    record(fleet, 2)
    assert len(calls) == 2
