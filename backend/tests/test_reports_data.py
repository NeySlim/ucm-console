"""What the reports count: changes between periods, days without a measure, days behind, the default period."""
import datetime

import pytest

from tests.support.aggregates import put
from tests.support.inventory import sign_in_admin
from tests.support.posture import DAY, NOW, data, fleet_states, iso, put_state
from tests.support.reports import DECEMBER, NOVEMBER, day_row, header, pdf_text, post, preview, section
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


def test_fleet_posture_counts_the_authorities_read(admin, fleet, monkeypatch):
    # bravo has three active CAs, delta never answered: counted apart, never as zero
    put_state(fleet, 2, answer=data(**{"cas.active": 3}))
    put_state(fleet, 4, answered=False)
    head = header(preview(admin, "fleet_posture").get_json()["data"])
    assert head["Authorities"] == "9 active, on 4 of 5 instances read"
    # an instance down or refused since its last answer keeps that answer: not read at the last poll
    put_state(fleet, 4, state="down", answer=data(**{"cas.active": 7}), answered=False)
    put_state(fleet, 5, state="auth_failed", answer=data(**{"cas.active": 5}), answered=False)
    head = header(preview(admin, "fleet_posture").get_json()["data"])
    assert head["Authorities"] == "7 active, on 3 of 5 instances read"
    put_state(fleet, 5)
    fr = header(preview(admin, "fleet_posture", "?lang=fr").get_json()["data"])
    assert fr["Autorités de certification"] == "9 actives, sur 4 des 5 instances lues"
    # the head is written after the six every report shares
    labels = [h["label"] for h in preview(admin, "fleet_posture").get_json()["data"]["header"]]
    assert labels[:6] == ["Scope", "Period", "Instances", "Produced by", "Produced on", "Console version"]
    assert labels[6:8] == ["Availability over the month", "Authorities"]


def test_nearest_authority_expiry_is_the_nearest_one_read_at_the_last_poll(admin, fleet):
    soon = iso(NOW + 30 * DAY)
    put_state(fleet, 3, answer=data(**{"cas.next_expiry": soon}))
    head = header(preview(admin, "fleet_posture").get_json()["data"])
    assert head["Nearest authority expiry"] == f"{soon[:10]} on charlie-lab"
    forecast = _rows(admin, "expiry_forecast", "expiries")
    assert [r[2] for r in forecast if r[1] == "CA"][0] == soon[:10]
    fr = header(preview(admin, "fleet_posture", "?lang=fr").get_json()["data"])
    assert fr["Échéance d’AC la plus proche"] == f"{soon[:10]} sur charlie-lab"
    # a nearer date kept by an instance down since then was not read at the last poll
    put_state(fleet, 1, state="down", answer=data(**{"cas.next_expiry": iso(NOW + 10 * DAY)}), answered=False)
    assert header(preview(admin, "fleet_posture").get_json()["data"])["Nearest authority expiry"] == \
        f"{soon[:10]} on charlie-lab"
    # beyond the forecast's twelve months the date is still given
    for ident in range(1, 6):
        put_state(fleet, ident, answer=data(**{"cas.next_expiry": iso(NOW + (500 + ident) * DAY)}))
    assert header(preview(admin, "fleet_posture").get_json()["data"])["Nearest authority expiry"] == \
        f"{iso(NOW + 501 * DAY)[:10]} on alpha-prod"
    for ident in range(1, 6):
        put_state(fleet, ident, answered=False)
    assert header(preview(admin, "fleet_posture").get_json()["data"])["Nearest authority expiry"] == \
        "No authority read"


@pytest.mark.parametrize("lang, note", [
    ("en", "Availability is the share of the measured time during which the instance answered the console; time when "
           "the console did not ask or could not read it is not counted. Authorities and their nearest expiry are "
           "those read at the last poll before production, not at the end of the period."),
    ("fr", "La disponibilité est la part du temps mesuré pendant laquelle l’instance a répondu à la console ; le temps "
           "où la console ne l’a pas interrogée ou n’a pas pu la lire n’est pas compté. Les AC et leur échéance la "
           "plus proche sont celles lues au dernier sondage avant la production, non à la fin de la période.")])
def test_fleet_posture_says_how_availability_is_measured(admin, lang, note):
    body = preview(admin, "fleet_posture", f"?lang={lang}").get_json()["data"]
    assert note in section(body, "posture")["note"]
    assert note in pdf_text(post(admin, "fleet_posture", "pdf", lang=lang).data)


def test_fleet_posture_head_counts_backup_and_release_days_as_their_reports(admin, fleet):
    for day in DECEMBER[:10]:
        day_row(fleet, 1, day)
    for day in DECEMBER[10:20]:
        day_row(fleet, 1, day, current=0, in_objective=0, running="3.3")
    put(fleet, 2, DECEMBER[0], version=None, on_current_version=None, backup_in_objective=None, backup_age_hours=None,
        objective_hours=24)
    for day in DECEMBER[1:4]:
        day_row(fleet, 2, day)
    summary = _rows(admin, "backup_evidence", "summary")
    currency = _rows(admin, "release_currency", "currency")
    # the same instance-days as the two reports: within objective (or current) of all, unread and unmeasured apart
    inside, unread, none = (sum(r[i] for r in summary) for i in (3, 5, 6))
    current, cur_unread, cur_none = (sum(r[i] for r in currency) for i in (2, 4, 5))
    assert (inside, unread, none, current, cur_unread, cur_none) == (13, 1, 131, 13, 1, 131)
    body = preview(admin, "fleet_posture").get_json()["data"]
    head = header(body)
    assert head["Days with a backup within objective"] == \
        f"{inside} of 155 instance-days ({inside * 100 // 155} %); {unread} not read, {none} without a measure"
    assert head["Days on the current release"] == \
        f"{current} of 155 instance-days ({current * 100 // 155} %); {cur_unread} not read, {cur_none} without a measure"
    # written at the end of the head, after the nearest authority expiry
    assert [h["label"] for h in body["header"]][8:] == \
        ["Nearest authority expiry", "Days with a backup within objective", "Days on the current release"]
    fr = header(preview(admin, "fleet_posture", "?lang=fr").get_json()["data"])
    assert fr["Jours sur la version courante"] == "13 sur 155 jours-instances (8 %) ; 1 non lu, 131 sans mesure"



def test_availability_under_a_tenth_of_an_instance_day_is_not_measured(admin, fleet):
    # alpha measured 8639 s (under a tenth of a day), bravo 8640 s: the column follows the head's threshold
    day_row(fleet, 1, DECEMBER[0])
    day_row(fleet, 2, DECEMBER[0])
    from sqlalchemy import text

    from ucm_console import db
    with db.engine_of(fleet).begin() as conn:
        conn.execute(text("UPDATE daily_aggregates SET available_seconds = 8639, unavailable_seconds = 0 "
                          "WHERE instance_id = 1"))
        conn.execute(text("UPDATE daily_aggregates SET available_seconds = 8000, unavailable_seconds = 640 "
                          "WHERE instance_id = 2"))
    posture = {r[0]: r for r in _rows(admin, "fleet_posture", "posture")}
    assert posture["alpha-prod"][-1] == "Not measured"
    assert posture["bravo-prod"][-1] == "92 %"
