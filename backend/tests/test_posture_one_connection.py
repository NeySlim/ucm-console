"""A posture read takes everything on the connection it is given (SQLite: a second connection opened while the
first holds its snapshot waits behind a writer that waits for the first; both fail at the busy timeout)."""
from sqlalchemy import event

from tests.support.posture import NOW, fleet_states
from ucm_console import db
from ucm_console.posture import reading


def test_a_posture_read_opens_no_other_connection(app, fleet):
    fleet_states(fleet)
    engine, opened = db.engine_of(app), []

    def checkout(*_):
        opened.append(1)

    with app.app_context(), engine.connect() as conn:
        event.listen(engine, "checkout", checkout)
        try:
            found = reading.read(conn, [1, 2, 3, 4, 5], NOW)
        finally:
            event.remove(engine, "checkout", checkout)
    assert [r.id for r in found] and opened == []


def test_the_poll_hooks_open_one_connection_each(app, fleet):
    from tests.support.alerts import held, outcome
    from ucm_console.aggregates import daily
    from ucm_console.posture import hook

    fleet_states(fleet)
    engine, opened = db.engine_of(app), []

    def checkout(*_):
        opened.append(1)

    with app.app_context(), held(app) as lease:
        # the first poll of the round fills the cache of current versions; the next ones read its period
        hook.record_causes({"id": 1, "name": "instance 1"}, "up", outcome(1, lease))
        event.listen(engine, "checkout", checkout)
        try:
            for callback in (hook.record_causes, daily.record_poll):
                opened.clear()
                callback({"id": 2, "name": "instance 2"}, "up", outcome(2, lease))
                # only the callback's own IMMEDIATE transaction: a second one would wait behind it on SQLite
                assert opened == [1], callback.__name__
        finally:
            event.remove(engine, "checkout", checkout)
