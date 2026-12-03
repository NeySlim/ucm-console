"""Rows older than 13 months (396 days) are purged by the collector that holds the lease."""
import datetime

from tests.support.aggregates import DAY, MIDNIGHT, put, rows
from tests.support.collector import make_collector

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def _day(age, today=MIDNIGHT + 3600):
    return datetime.datetime.fromtimestamp(today - age * DAY, datetime.UTC).strftime("%Y-%m-%d")


def test_rows_older_than_thirteen_months_are_purged(admin, enrolled, app, auth):
    auth.clock.t = MIDNIGHT + 3600
    for age in (400, 397, 396, 30, 0):
        put(app, enrolled, _day(age))
    collector = make_collector(app, auth.clock)
    try:
        collector.step()
    finally:
        collector.close()
    assert [r["day"] for r in rows(app)] == [_day(a) for a in (396, 30, 0)]


def test_rows_of_day_396_are_kept(admin, enrolled, app, auth):
    auth.clock.t = MIDNIGHT + 3600
    put(app, enrolled, _day(396))
    put(app, enrolled, _day(397))
    collector = make_collector(app, auth.clock)
    try:
        collector.step()
    finally:
        collector.close()
    assert [r["day"] for r in rows(app)] == [_day(396)]
