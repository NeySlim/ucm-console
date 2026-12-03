"""Closed alerts are kept 13 months; an alert goes with its instance."""
import pytest
from sqlalchemy import text

from tests.support.alerts import alerts, execute, poll
from tests.support.collector import make_collector
from tests.support.posture import NOW, data, fleet_states, put_state
from ucm_console import db
from ucm_console.collector.scheduler import PERIOD

DAY = 86400
FAILED = data(**{"backup.last_outcome": "failed"})


@pytest.fixture
def world(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    fleet_states(fleet)
    return fleet


def _closed(app, ident, age, nature):
    execute(app, "INSERT INTO alerts (instance_id, dimension, nature, severity, severity_changed_at, state, "
                 "opened_at, closed_at, concordant_reads) VALUES (:i, 'backup', :n, 'action', :t, 'closed', :t, :t, 3)",
            {"i": ident, "n": nature, "t": NOW - age * DAY})


def _purge(app, auth):
    collector = make_collector(app, auth.clock)
    try:
        assert collector.step()
    finally:
        collector.close()


def test_closed_alerts_are_purged_after_thirteen_months(world, auth):
    _closed(world, 1, 430, "old")
    _closed(world, 1, 380, "kept")
    execute(world, "INSERT INTO alerts (instance_id, dimension, nature, severity, severity_changed_at, state, "
                   "opened_at, concordant_reads) VALUES (1, 'backup', 'live', 'action', :t, 'open', :t, 3)",
            {"t": NOW - 500 * DAY})
    # the collector's hourly purge, under its lease
    _purge(world, auth)
    assert sorted(a["nature"] for a in alerts(world, 1)) == ["kept", "live"]


def test_retention_ends_at_day_396(world, auth):
    # the same 13 months as the daily aggregates
    _closed(world, 1, 396, "kept")
    _closed(world, 1, 397, "gone")
    _purge(world, auth)
    assert [a["nature"] for a in alerts(world, 1)] == ["kept"]


def test_alerts_go_with_their_instance(world, auth):
    put_state(world, 2, answer=FAILED)
    poll(world, 2, 3)
    assert len(alerts(world, 2)) == 1
    execute(world, "DELETE FROM instances WHERE id = 2")
    with db.engine_of(world).connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM alerts WHERE instance_id = 2")).scalar() == 0
        assert conn.execute(text("SELECT COUNT(*) FROM alert_reads WHERE instance_id = 2")).scalar() == 0
