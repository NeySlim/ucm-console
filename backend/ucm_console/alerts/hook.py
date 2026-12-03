"""After each poll, and after the posture recorded its causes, the alerts of that instance take their step."""
from .. import db
from ..collector import hooks
# imported first so that the posture callback is registered, hence run, before this one
from ..posture import hook as posture_hook
from . import lifecycle


@hooks.after_poll
def step_alerts(instance, state, outcome):
    now = outcome.polled_at
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        outcome.guard(conn)
        # no posture recorded for this poll: no dimension was read, nothing is counted
        lifecycle.step(conn, instance["id"], now, outcome.shared.get(posture_hook.READ, frozenset()),
                       outcome.state)
