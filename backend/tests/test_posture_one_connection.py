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
