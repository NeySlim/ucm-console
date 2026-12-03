"""Alert tests: poll an instance of the test fleet as the collector does, and read the alerts back."""
from sqlalchemy import text

from ucm_console import db
from ucm_console.auth import clock
from ucm_console.collector import hooks
from ucm_console.collector.poll import Outcome


def outcome(ident):
    """What a written poll of `ident` hands its callbacks, at the test clock."""
    return Outcome(ident, f"instance {ident}", "up", "up", "ok", True, 0, "confirmed", polled_at=clock.now())


def poll(app, ident, times=1):
    """`times` interrogations: every after_poll callback, in registration order, as a poll runs them."""
    with app.app_context():
        for _ in range(times):
            hooks.run({"id": ident, "name": f"instance {ident}"}, "up", outcome(ident))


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
