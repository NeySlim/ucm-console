"""Transitions older than the retention (30 days by default, a setting) are purged by the collector."""
from sqlalchemy import text

from tests.support.collector import make_collector, transitions
from ucm_console import db
from ucm_console.collector.scheduler import RETENTION

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")

DAY = 86400


def _transition(app, ident, at):
    with db.engine_of(app).begin() as conn:
        conn.execute(text("INSERT INTO state_transitions (instance_id, at, from_state, to_state, cause) "
                          "VALUES (:i, :at, 'up', 'down', 'down')"), {"i": ident, "at": at})


def test_old_transitions_are_purged(admin, enrolled, app, auth):
    now = auth.clock()
    for age in (40, 31, 29, 8, 1):
        _transition(app, enrolled, now - age * DAY)
    collector = make_collector(app, auth.clock)
    try:
        collector.step()
        assert [(now - t["at"]) // DAY for t in transitions(app, enrolled)] == [29, 8, 1]

        auth.set(RETENTION, 7)
        # the purge runs once an hour
        collector.step()
        assert len(transitions(app, enrolled)) == 3
        auth.clock.advance(3600)
        collector.step()
        # the collector's own first poll (pending to up) is recent and stays
        assert [(now - t["at"]) // DAY for t in transitions(app, enrolled) if t["to_state"] == "down"] == [1]
    finally:
        collector.close()
    history = admin.browser.get(f"/api/v1/instances/{enrolled}/history").get_json()["data"]
    assert history["retention_days"] == 7
    assert [t["to"] for t in history["transitions"] if t["to"] == "down"] == ["down"]
