"""What the daily row holds: figures and verdicts, never a text an instance sent."""
from sqlalchemy import text

from tests.support.aggregates import MIDNIGHT, rows
from tests.support.collector import poll
from ucm_console import db

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")

MARK = "SECRETMARK-4471"


def test_columns_hold_no_text_from_an_instance(admin, fake_instance, enrolled, collector, app, auth):
    fake_instance.respond(**{"set": {"health": {"status": "degraded", "message": MARK,
                                                "checks": {MARK: {"status": MARK}}},
                                     "install": {"family": MARK}}})
    assert admin.patch(enrolled, {"name": f"name-{MARK}"}).status_code == 200
    auth.clock.t = MIDNIGHT + 3600
    poll(collector, enrolled)
    [row] = rows(app, enrolled)
    assert row["polls"] == 1
    with db.engine_of(app).connect() as conn:
        dump = [tuple(r) for r in conn.execute(text("SELECT * FROM daily_aggregates"))]
    assert MARK not in repr(dump)
    assert all(not isinstance(v, str) or v in ("ok", "watch", "action", "unread", "2027-01-15", "3.4")
               for v in row.values())


def test_objective_applied_is_recorded(admin, fake_instance, enrolled, collector, app, auth):
    with db.engine_of(app).begin() as conn:
        conn.execute(text("UPDATE objectives SET backup_max_age_hours = 99999 WHERE kind = 'default'"))
    auth.clock.t = MIDNIGHT + 3600
    poll(collector, enrolled)
    [row] = rows(app, enrolled)
    assert row["objective_hours"] == 99999 and row["backup_in_objective"] == 1
