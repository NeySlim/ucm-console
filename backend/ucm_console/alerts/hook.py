"""After each poll, and after the posture recorded its causes, the alerts of that instance take their step."""
from .. import db
from ..auth import clock
from ..collector import hooks
# imported first so that the posture callback is registered, hence run, before this one
from ..posture import hook as _posture_hook  # noqa: F401
from . import lifecycle


@hooks.after_poll
def step_alerts(instance, state, outcome):
    now = clock.now()
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        lifecycle.step(conn, instance["id"], now)
        lifecycle.purge(conn, now)
