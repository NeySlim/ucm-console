"""Audit test helpers: write probe entries, read and tamper with the journal as someone holding the base would."""
from sqlalchemy import text

from ucm_console import audit_sink, db
from ucm_console.audit import chain

CONTENT = ("occurred_at", "actor", "role", "address", "user_agent", "action", "result",
           "instance_id", "instance_name", "details", "prev_hash", "hash")


def write(app, count, action="instance_edited", **kwargs):
    with app.app_context():
        for i in range(count):
            audit_sink.record(action, "ok", details={"i": i}, **kwargs)


def verify(app):
    with app.app_context():
        return chain.verify_database(db.engine_of(app))


def rows(app):
    with db.engine_of(app).connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text("SELECT * FROM audit_log ORDER BY rank"))]


def entries(app):
    """The journal as entries (details parsed), whatever process wrote them."""
    with db.engine_of(app).connect() as conn:
        return [chain.from_row(r) for r in conn.execute(text("SELECT * FROM audit_log ORDER BY rank"))]


def execute(app, sql, params=None):
    with db.engine_of(app).begin() as conn:
        conn.execute(text(sql), params or {})


def put_content(app, rank, row):
    sets = ", ".join(f"{c} = :{c}" for c in CONTENT)
    execute(app, f"UPDATE audit_log SET {sets} WHERE rank = :rank", {**{c: row[c] for c in CONTENT}, "rank": rank})
