"""Alert tests: poll an instance of the test fleet as the collector does, and read the alerts back."""
import contextlib
import functools

from sqlalchemy import text

from ucm_console import db
from ucm_console.auth import clock
from ucm_console.collector import hooks
from ucm_console.collector.lease import Lease
from ucm_console.collector.poll import Outcome


@contextlib.contextmanager
def held(app):
    """The collector's lease, held while the callbacks write."""
    lease = Lease(db.engine_of(app))
    assert lease.acquire()
    try:
        yield lease
    finally:
        lease.release()


def outcome(ident, lease):
    """What a written poll of `ident` hands its callbacks, at the test clock."""
    return Outcome(ident, f"instance {ident}", "up", "up", "ok", True, 0, "confirmed", polled_at=clock.now(),
                   guard=functools.partial(lease.guard, token=lease.token))


def poll(app, ident, times=1):
    """`times` interrogations: every after_poll callback, in registration order, as a poll runs them."""
    with app.app_context(), held(app) as lease:
        for _ in range(times):
            hooks.run({"id": ident, "name": f"instance {ident}"}, "up", outcome(ident, lease))


def alerts(app, ident=None):
    with db.engine_of(app).connect() as conn:
        rows = conn.execute(text("SELECT * FROM alerts" + (" WHERE instance_id = :i" if ident else "") +
                                 " ORDER BY id"), {"i": ident} if ident else {})
        return [dict(r) for r in rows.mappings()]


def live(app, ident, nature=None):
    return [a for a in alerts(app, ident) if a["state"] != "closed" and nature in (None, a["nature"])]


def execute(app, sql, params=None):
    with db.engine_of(app).begin() as conn:
        return conn.execute(text(sql), params or {})
