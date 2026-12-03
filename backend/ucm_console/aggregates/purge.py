"""Rows older than 13 months (396 days) go, under the collector's lease like every other write."""
from sqlalchemy import text

from .. import db
from ..history import KEEP_DAYS
from .daily import day_of


def purge(app, lease, now):
    """The count removed: the days before today minus 396 days."""
    limit = day_of(now - KEEP_DAYS * 86400)
    with db.engine_of(app).connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        lease.guard(conn)
        return conn.execute(text("DELETE FROM daily_aggregates WHERE day < :limit"), {"limit": limit}).rowcount
