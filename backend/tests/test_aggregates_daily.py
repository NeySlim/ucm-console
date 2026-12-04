"""The daily row of an instance: counts of the day, replay, restart, UTC boundary, days without a poll."""
from sqlalchemy import text

from tests.support.aggregates import DAY, MIDNIGHT, rows
from tests.support.collector import make_collector, poll
from ucm_console import db
from ucm_console.collector import hooks

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def test_counts_of_a_day(admin, fake_instance, enrolled, collector, auth):
    auth.clock.t = MIDNIGHT + 3600
    poll(collector, enrolled)
    auth.clock.advance(60)
    fake_instance.respond(status=503)
    poll(collector, enrolled)
    auth.clock.advance(60)
    fake_instance.respond()
    poll(collector, enrolled)
    [row] = rows(admin.env.app, enrolled)
    assert (row["day"], row["polls"], row["answers"]) == ("2027-01-15", 3, 2)
    assert row["version"] == "3.4" and row["objective_hours"] == 168
    assert row["availability"] == "action" and row["backup_in_objective"] == 0
    assert row["backup_age_hours"] > 168


def test_replayed_poll_is_not_counted_twice(admin, fake_instance, enrolled, collector, auth):
    auth.clock.t = MIDNIGHT + 3600
    outcome = poll(collector, enrolled)
    for _ in range(3):
        with admin.env.app.app_context():
            hooks.run({"id": enrolled, "name": "pki"}, outcome.state, outcome)
    assert [(r["polls"], r["answers"]) for r in rows(admin.env.app)] == [(1, 1)]


def test_restart_midday_keeps_the_counts(admin, fake_instance, enrolled, collector, app, auth):
    auth.clock.t = MIDNIGHT + 3600
    poll(collector, enrolled)
    collector.close()
    collector.lease.release()
    auth.clock.advance(7200)
    restarted = make_collector(app, auth.clock)
    try:
        poll(restarted, enrolled)
    finally:
        restarted.close()
    assert [(r["day"], r["polls"], r["answers"]) for r in rows(app)] == [("2027-01-15", 2, 2)]


def test_day_boundary_is_utc(admin, fake_instance, enrolled, collector, app, auth):
    auth.clock.t = MIDNIGHT + DAY - 20
    poll(collector, enrolled)
    auth.clock.advance(40)
    poll(collector, enrolled)
    assert [(r["day"], r["polls"]) for r in rows(app)] == [("2027-01-15", 1), ("2027-01-16", 1)]


def test_day_without_poll_has_no_row(admin, fake_instance, enrolled, collector, app, auth):
    auth.clock.t = MIDNIGHT + 3600
    poll(collector, enrolled)
    auth.clock.advance(3 * DAY)
    poll(collector, enrolled)
    assert [r["day"] for r in rows(app)] == ["2027-01-15", "2027-01-18"]


def test_time_of_each_poll_goes_to_its_class(admin, fake_instance, enrolled, collector, app, auth):
    # an answer, a connection closed (the state stays up), a safe mode, a refused key, an answer: each poll gives
    # the minute before it to its class
    auth.clock.t = MIDNIGHT + 3600
    poll(collector, enrolled)
    for behaviour in ({"close": True}, {"status": 503}, {"status": 401}, {}):
        auth.clock.advance(60)
        fake_instance.respond(**behaviour)
        poll(collector, enrolled)
    [row] = rows(app, enrolled)
    assert (row["available_seconds"], row["unavailable_seconds"], row["unread_seconds"]) == (60, 120, 60)


def test_failed_poll_after_the_key_is_repaired_is_unavailable(admin, fake_instance, enrolled, collector, app, auth):
    # the unsealable flag stays until the key is read again: only the poll that could not unseal it is skipped
    auth.clock.t = MIDNIGHT + 3600
    poll(collector, enrolled)
    with db.engine_of(app).begin() as conn:
        sealed = conn.execute(text("SELECT api_key_sealed FROM instances WHERE id = :i"), {"i": enrolled}).scalar()
        conn.execute(text("UPDATE instances SET api_key_sealed = 'not-a-sealed-key' WHERE id = :i"), {"i": enrolled})
    auth.clock.advance(60)
    assert poll(collector, enrolled).key_flags == ({"code": "key_unsealable"},)
    with db.engine_of(app).begin() as conn:
        conn.execute(text("UPDATE instances SET api_key_sealed = :s WHERE id = :i"), {"s": sealed, "i": enrolled})
    auth.clock.advance(60)
    fake_instance.respond(close=True)
    outcome = poll(collector, enrolled)
    assert not outcome.answered and outcome.key_flags == ({"code": "key_unsealable"},)
    [row] = rows(app, enrolled)
    assert (row["polls"], row["available_seconds"], row["unavailable_seconds"]) == (2, 0, 120)
