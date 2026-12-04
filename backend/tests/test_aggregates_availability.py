"""Availability weighted by time: each written poll gives the time since the one before to what it found."""
import datetime
import functools

import pytest

from tests.support.aggregates import rows
from tests.support.alerts import held
from tests.support.inventory import sign_in_admin
from tests.support.posture import fleet_states
from tests.support.reports import header, preview, section
from ucm_console.aggregates import daily
from ucm_console.collector.poll import KEY_UNSEALABLE, Outcome
from ucm_console.collector.scheduler import BACKOFF_CAP

DAY = 86400
# 2026-10-31 23:30 UTC: the poll that opens November's first interval
EVE = int(datetime.datetime(2026, 10, 31, 23, 30, tzinfo=datetime.UTC).timestamp())
NOVEMBER_1 = EVE + 1800
KINDS = {
    "up": ("up", True, False), "degraded": ("degraded", True, False), "maintenance": ("maintenance", True, False),
    "down": ("down", False, True), "failing": ("up", False, True), "safe_mode": ("safe_mode", False, False),
    "refused": ("auth_failed", False, False), "tls": ("tls_mismatch", False, False),
    "unsupported": ("unsupported", False, False), "other": ("identity_changed", True, False),
}


@pytest.fixture
def admin(auth, fleet):
    fleet_states(fleet)
    return sign_in_admin(auth).browser


def _poll(app, lease, ident, at, kind, unsealable=False):
    state, answered, failed = KINDS[kind]
    flags = ({"code": KEY_UNSEALABLE},) if unsealable else ()
    outcome = Outcome(ident, f"instance {ident}", state, state, "ok", answered, 0, "confirmed", key_flags=flags,
                      polled_at=at, guard=functools.partial(lease.guard, token=lease.token), connection_failed=failed,
                      unsealable=unsealable)
    daily.record_poll({"id": ident, "name": f"instance {ident}"}, state, outcome)


def _run(app, ident, plan):
    """`plan`: (first instant, step, last instant included, kind), in order."""
    with app.app_context(), held(app) as lease:
        for first, step, last, kind in plan:
            for at in range(first, last + 1, step):
                _poll(app, lease, ident, at, kind)


def _seconds(app, ident):
    found = rows(app, ident)
    return tuple(sum(r[c] for r in found) for c in ("available_seconds", "unavailable_seconds", "unread_seconds"))


def test_three_days_down_in_thirty_is_ninety_percent(admin, fleet):
    # polls every 30 minutes, every 15 while down: counting polls or answers would not give 90 %
    outage, back = NOVEMBER_1 + 26 * DAY, NOVEMBER_1 + 29 * DAY
    _run(fleet, 1, [(EVE, 1800, outage, "up"), (outage + 900, 900, back, "down"),
                    (back + 1800, 1800, NOVEMBER_1 + 30 * DAY - 1800, "up")])
    assert _seconds(fleet, 1) == (27 * DAY, 3 * DAY, 0)
    body = preview(admin, "fleet_posture", "?period=2026-11").get_json()["data"]
    assert header(body)["Availability over the month"] == "90 % over 30 of 150 instance-days"
    posture = {r[0]: r[-1] for r in section(body, "posture")["rows"]}
    assert posture == {"alpha-prod": "90 %", "bravo-prod": "Not measured", "charlie-lab": "Not measured",
                       "delta-staging": "Not measured", "echo-bare": "Not measured"}
    fr = preview(admin, "fleet_posture", "?period=2026-11&lang=fr").get_json()["data"]
    assert header(fr)["Disponibilité sur le mois"] == "90 % sur 30 des 150 jours-instances"


def test_a_refusal_counts_neither_way(admin, fleet):
    start = NOVEMBER_1 + DAY
    _run(fleet, 1, [(start, 900, start + 9 * 900, "up"), (start + 10 * 900, 900, start + 19 * 900, "refused"),
                    (start + 20 * 900, 900, start + 29 * 900, "up")])
    assert _seconds(fleet, 1) == (19 * 900, 0, 10 * 900)
    body = preview(admin, "fleet_posture", "?period=2026-11").get_json()["data"]
    # 100 % with no time unavailable; the refused time is not measured
    assert header(body)["Availability over the month"] == "100 % over 0.1 of 150 instance-days"
    assert section(body, "posture")["rows"][0][-1] == "100 %"


def test_under_a_tenth_of_an_instance_day_is_not_measured(admin, fleet):
    # ten minutes measured: never "100 % over 0 of 150 instance-days"
    start = NOVEMBER_1 + DAY
    _run(fleet, 1, [(start, 600, start + 600, "up")])
    assert _seconds(fleet, 1) == (600, 0, 0)
    body = preview(admin, "fleet_posture", "?period=2026-11").get_json()["data"]
    assert header(body)["Availability over the month"] == "Not measured"


def test_one_second_down_is_not_a_hundred_percent(admin, fleet):
    start = NOVEMBER_1 + DAY
    last = start + 47 * 1800
    _run(fleet, 1, [(start, 1800, last, "up"), (last + 1, 1, last + 1, "failing")])
    body = preview(admin, "fleet_posture", "?period=2026-11").get_json()["data"]
    assert section(body, "posture")["rows"][0][-1] == "99 %"


def test_gap_beyond_twice_the_backoff_is_not_measured(admin, fleet):
    start = NOVEMBER_1 + DAY
    _run(fleet, 1, [(start, 3 * 3600, start + 3 * 3600, "up")])
    assert _seconds(fleet, 1) == (2 * BACKOFF_CAP, 0, 0)


@pytest.mark.parametrize("kind, counted", [
    ("up", 0), ("degraded", 0), ("maintenance", 0), ("down", 1), ("failing", 1), ("safe_mode", 1),
    ("refused", 2), ("tls", 2), ("unsupported", 2), ("other", 2)])
def test_each_poll_falls_in_one_class(admin, fleet, kind, counted):
    start = NOVEMBER_1 + DAY
    _run(fleet, 1, [(start, 600, start, "up"), (start + 600, 600, start + 600, kind)])
    expected = [0, 0, 0]
    expected[counted] = 600
    assert _seconds(fleet, 1) == tuple(expected)


def test_nothing_without_a_poll_and_none_for_an_unsealable_key(admin, fleet):
    start = NOVEMBER_1 + DAY
    with fleet.app_context(), held(fleet) as lease:
        _poll(fleet, lease, 1, start, "up")
        _poll(fleet, lease, 1, start + 600, "failing", unsealable=True)
        # the same poll again counts nothing
        _poll(fleet, lease, 1, start + 600, "up")
        _poll(fleet, lease, 1, start + 600, "up")
    assert _seconds(fleet, 1) == (600, 0, 0)
    body = preview(admin, "fleet_posture", "?period=2026-10").get_json()["data"]
    assert header(body)["Availability over the month"] == "Not measured"
    assert {r[-1] for r in section(body, "posture")["rows"]} == {"Not measured"}
