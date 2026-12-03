"""After each poll the collector wrote, the causes of that instance are evaluated and recorded."""
import threading

from flask import current_app

from .. import db, settings
from ..collector import hooks
from ..collector.scheduler import PERIOD
from . import queue, reading

_KEY = "posture.current_versions"
# in outcome.shared: the dimensions this poll read wholly, for the alerts that step after
READ = "posture.read"
_lock = threading.Lock()


def current_versions(conn, now):
    """The fleet's current versions, read once per collector round (one period) rather than once per poll."""
    with _lock:
        cached = current_app.extensions.get(_KEY)
    if cached is not None and cached[0] <= now < cached[0] + settings.get(PERIOD, conn):
        return cached[1]
    versions = reading.current(conn)
    with _lock:
        current_app.extensions[_KEY] = (now, versions)
    return versions


@hooks.after_poll
def record_causes(instance, state, outcome):
    now = outcome.polled_at
    read = None
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        outcome.guard(conn)
        found = reading.read(conn, [instance["id"]], now, current_versions(conn, now))
        if found:
            queue.sync(conn, found[0].id, found[0].posture, now)
            read = frozenset(queue.read_dimensions(found[0].posture))
    # shared once committed: causes rolled back are not seen, so the alerts must not count them absent
    if read is not None:
        outcome.shared[READ] = read
