"""Daily aggregates in tests: the rows as the base holds them."""
from sqlalchemy import text

from ucm_console import db

# 2027-01-15 00:00 UTC; the test clock starts eight hours later
MIDNIGHT = 1_799_971_200
DAY = 86400


def rows(app, ident=None):
    sql = "SELECT * FROM daily_aggregates" + (" WHERE instance_id = :i" if ident is not None else "")
    with db.engine_of(app).connect() as conn:
        return [dict(r) for r in conn.execute(text(sql + " ORDER BY instance_id, day"), {"i": ident}).mappings()]


def put(app, ident, day, **values):
    """A row as an earlier collector left it."""
    values = {"polls": 1, "answers": 1, "last_poll_at": 1, **values}
    names = ["instance_id", "day", *values]
    with db.engine_of(app).begin() as conn:
        conn.execute(text(f"INSERT INTO daily_aggregates ({', '.join(names)}) "
                          f"VALUES ({', '.join(':' + n for n in names)})"), {"instance_id": ident, "day": day, **values})
