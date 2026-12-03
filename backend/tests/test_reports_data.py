"""What the reports count: changes between periods, days without a measure, days behind, the default period."""
import datetime

import pytest

from tests.support.aggregates import put
from tests.support.inventory import sign_in_admin
from tests.support.posture import fleet_states
from tests.support.reports import DECEMBER, NOVEMBER, day_row, header, post, preview, section
from ucm_console.reports import period


@pytest.fixture
def admin(auth, fleet):
    fleet_states(fleet)
    return sign_in_admin(auth).browser


def _rows(browser, nature, key, query=""):
    return section(preview(browser, nature, query).get_json()["data"], key)["rows"]


def test_default_period_is_previous_calendar_month(auth, admin):
    assert header(preview(admin, "fleet_posture").get_json()["data"])["Period"] == "2026-12-01 to 2026-12-31"
    default = period.default_period
    assert default(datetime.date(2027, 1, 15)).label == "2026-12"
    assert default(datetime.date(2027, 3, 1)).days()[-1] == "2027-02-28"
    assert default(datetime.date(2026, 1, 31)).first == datetime.date(2025, 12, 1)
    body = admin.get("/api/v1/reports").get_json()["data"]
    assert body["default_period"] == "2026-12"
    # the month under way stops today; the future is refused, so is anything but YYYY-MM
    assert header(preview(admin, "fleet_posture", "?period=2027-01").get_json()["data"])["Period"] == \
        "2027-01-01 to 2027-01-15"
    for bad in ("2027-02", "2026-13", "december", "2026-1", "٢026-12", "0000-01", "0001-01", "1999-12"):
        resp = preview(admin, "fleet_posture", f"?period={bad}")
        assert (resp.status_code, resp.get_json()["error"]["code"]) == (400, "invalid_period"), bad
    assert post(admin, "fleet_posture", "pdf", period="0001-01").status_code == 400
    assert header(preview(admin, "fleet_posture", "?period=2000-01").get_json()["data"])["Period"] == \
        "2000-01-01 to 2000-01-31"
    refused = preview(admin, "fleet_posture", "?period=1999-12").get_json()["error"]
    assert refused["message"] == "period is not before 2000-01."
    first = period.parse("2000-01", datetime.date(2027, 1, 15))
    assert first.previous().label == "1999-12"
    assert preview(admin, "fleet_posture", "?period=2000-01").status_code == 200


def test_fleet_posture_changes_since_previous_period(admin, fleet):
    # 1 got worse on backup, 2 got better on version, 3 did not change, 4 has no earlier measure
    day_row(fleet, 1, NOVEMBER[-1])
    day_row(fleet, 1, DECEMBER[-1], backup="action")
    day_row(fleet, 2, NOVEMBER[-1], version="watch")
    day_row(fleet, 2, DECEMBER[-1])
    day_row(fleet, 3, NOVEMBER[-1])
    day_row(fleet, 3, DECEMBER[-1])
    day_row(fleet, 4, DECEMBER[-1], backup="watch")
    changes = _rows(admin, "fleet_posture", "changes")
    assert changes == [["alpha-prod", "Backup", "In order", "Action required", "Worse"],
                       ["bravo-prod", "Version", "To watch", "In order", "Better"]]
    posture = {r[0]: r for r in _rows(admin, "fleet_posture", "posture")}
    assert posture["alpha-prod"][1:3] == ["https://alpha.example.test", "env:production"]
    assert "Action required" in posture["alpha-prod"]
    # an instance with no row in the period is "No measure" in every dimension
    assert set(posture["echo-bare"][4:-1]) == {"No measure"} and posture["echo-bare"][3] == 0
    assert posture["echo-bare"][-1] == "Not measured"


def test_days_without_measure_are_not_counted_good(admin, fleet):
    for day in DECEMBER[:10]:
        day_row(fleet, 1, day)
    # an unread day (no flag) and a day outside the objective
    put(fleet, 2, DECEMBER[0], version=None, on_current_version=None, backup_in_objective=None, backup_age_hours=None,
        objective_hours=24)
    day_row(fleet, 2, DECEMBER[1], in_objective=0)
    summary = {r[0]: r for r in _rows(admin, "backup_evidence", "summary")}
    # name, objective, worst age, in objective, outside, not read, without measure
    assert summary["alpha-prod"][3:] == [10, 0, 0, 21]
    assert summary["bravo-prod"][3:] == [0, 1, 1, 29]
    assert summary["charlie-lab"][3:] == [0, 0, 0, 31]
    days = _rows(admin, "backup_evidence", "days")
    assert len(days) == 5 * 31
    gone = [r for r in days if r[0] == "charlie-lab"]
    assert {r[4] for r in gone} == {"No measure"} and {r[2] for r in gone} == {None}
    assert [r[4] for r in days if r[0] == "bravo-prod"][:2] == ["Not read", "Outside objective"]


def test_release_currency_days_behind(admin, fleet):
    for day in DECEMBER[:10]:
        day_row(fleet, 1, day)
    for day in DECEMBER[10:20]:
        day_row(fleet, 1, day, current=0, running="3.3")
    # the last poll of a day was not read: the day is not read, never current
    for day in DECEMBER[20:25]:
        put(fleet, 1, day, version=None, on_current_version=None, backup_in_objective=None, backup_age_hours=None,
            objective_hours=168)
    for day in DECEMBER[:5]:
        day_row(fleet, 2, day)
    for day in DECEMBER[5:]:
        day_row(fleet, 2, day, current=0, running="3.3")
    # behind, then not read for a day, then behind again: the run restarts after the unread day
    for day in DECEMBER[19:25] + DECEMBER[26:]:
        day_row(fleet, 3, day, current=0, running="3.3")
    put(fleet, 3, DECEMBER[25], version=None, on_current_version=None, backup_in_objective=None,
        backup_age_hours=None, objective_hours=168)
    rows = {r[0]: r for r in _rows(admin, "release_currency", "currency")}
    # name, version, current, behind, not read, without measure, behind since
    assert rows["alpha-prod"][1:] == ["3.3", 10, 10, 5, 6, None]
    assert rows["bravo-prod"][1:] == ["3.3", 5, 26, 0, 0, DECEMBER[5]]
    assert rows["charlie-lab"][1:] == ["3.3", 0, 11, 1, 19, DECEMBER[26]]
    assert rows["echo-bare"][1:] == [None, 0, 0, 0, 31, None]
