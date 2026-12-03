"""The callbacks of a real collector poll: one instant for all, in the order posture then alerts."""
import time

from sqlalchemy import text

from tests.support.aggregates import rows
from tests.support.alerts import live
from tests.support.collector import make_collector, poll
from ucm_console import db
from ucm_console.alerts.hook import step_alerts
from ucm_console.collector import hooks

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def test_one_poll_instant_for_every_callback(admin, fake_instance, enrolled, collector, auth):
    # the clock moves between the posture and the alerts: the alerts still read the poll's instant
    def tic(instance, state, outcome):
        auth.clock.advance(1)

    hooks._CALLBACKS.insert(hooks._CALLBACKS.index(step_alerts), tic)
    try:
        for _ in range(3):
            poll(collector, enrolled)
            auth.clock.advance(60)
    finally:
        hooks.remove(tic)
    assert [a["nature"] for a in live(admin.env.app, enrolled)]


def _count(app, table):
    with db.engine_of(app).connect() as conn:
        return conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()


def test_callbacks_write_nothing_once_the_lease_is_taken(admin, fake_instance, enrolled, collector, app):
    # another process takes the lease after the poll's write, before its callbacks
    def takeover(instance, state, outcome):
        with db.engine_of(app).begin() as conn:
            conn.execute(text("UPDATE collector_lease SET holder = 'another-process'"))

    hooks._CALLBACKS.insert(0, takeover)
    try:
        poll(collector, enrolled)
    finally:
        hooks.remove(takeover)
    assert (_count(app, "causes"), _count(app, "alert_reads"), _count(app, "daily_aggregates")) == (0, 0, 0)


def test_alerts_write_nothing_once_the_lease_is_taken(admin, fake_instance, enrolled, collector, app, auth):
    for _ in range(2):
        poll(collector, enrolled)
        auth.clock.advance(60)

    def takeover(instance, state, outcome):
        with db.engine_of(app).begin() as conn:
            conn.execute(text("UPDATE collector_lease SET holder = 'another-process'"))

    # the third concordant read reaches the alerts after the lease went: no alert opens
    hooks._CALLBACKS.insert(hooks._CALLBACKS.index(step_alerts), takeover)
    try:
        poll(collector, enrolled)
    finally:
        hooks.remove(takeover)
    assert live(app, enrolled) == []
    with db.engine_of(app).connect() as conn:
        assert {r[0] for r in conn.execute(text("SELECT present_reads FROM alert_reads"))} == {2}


def test_daily_row_counts_the_poll_it_was_handed(admin, fake_instance, enrolled, collector, app, auth):
    outcome = poll(collector, enrolled)
    # a later poll time in the state does not make the replayed poll a new one
    with db.engine_of(app).begin() as conn:
        conn.execute(text("UPDATE instance_state SET last_poll_at = last_poll_at + 3600"))
    with app.app_context():
        hooks.run({"id": enrolled, "name": "pki"}, outcome.state, outcome)
    assert [(r["polls"], r["last_poll_at"]) for r in rows(app)] == [(1, outcome.polled_at)]


def test_alerts_step_after_the_posture_on_a_real_poll(admin, fake_instance, enrolled, app):
    # the collector on the real clock: the alerts count what the posture of the same poll read
    collector = make_collector(app, time.time)
    try:
        for _ in range(3):
            poll(collector, enrolled)
    finally:
        collector.close()
    assert ("expiry", "ca_expiring_critical") in [(a["dimension"], a["nature"]) for a in live(app, enrolled)]


def test_causes_rolled_back_are_not_counted_absent(admin, fake_instance, enrolled, collector, app, auth):
    from sqlalchemy import event

    for _ in range(3):
        poll(collector, enrolled)
        auth.clock.advance(60)
    assert live(app, enrolled)
    engine = db.engine_of(app)
    failures = {"left": 0}

    def fail_posture_commit(conn):
        if failures["left"]:
            failures["left"] -= 1
            raise RuntimeError("commit failed")

    def arm(instance, state, outcome):
        failures["left"] = 1

    # the posture's commit fails three polls in a row: its causes were not refreshed, the alerts stay open
    hooks._CALLBACKS.insert(0, arm)
    event.listen(engine, "commit", fail_posture_commit)
    try:
        for _ in range(3):
            poll(collector, enrolled)
            auth.clock.advance(60)
    finally:
        event.remove(engine, "commit", fail_posture_commit)
        hooks.remove(arm)
    assert live(app, enrolled)


def test_a_lease_taken_over_stops_the_callbacks_quietly(admin, fake_instance, enrolled, collector, app, caplog):
    import logging

    from ucm_console.collector.lease import LeaseLost

    ran = []

    def lost(instance, state, outcome):
        raise LeaseLost("taken")

    def after(instance, state, outcome):
        ran.append(instance["id"])

    hooks._CALLBACKS.insert(0, lost)
    hooks._CALLBACKS.insert(1, after)
    caplog.set_level(logging.INFO, logger="ucm_console.collector.hooks")
    try:
        poll(collector, enrolled)
    finally:
        hooks.remove(lost)
        hooks.remove(after)
    assert ran == []
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR and r.name == "ucm_console.collector.hooks"]
