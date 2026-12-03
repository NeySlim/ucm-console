"""After each poll the collector wrote, the causes of that instance are evaluated and recorded."""
from .. import db
from ..auth import clock
from ..collector import hooks
from . import queue, reading


@hooks.after_poll
def record_causes(instance, state, outcome):
    now = clock.now()
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        found = reading.read(conn, [instance["id"]], now)
        if found:
            queue.sync(conn, found[0].id, found[0].posture, now)
