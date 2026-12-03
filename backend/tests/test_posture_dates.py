"""A date outside what a datetime holds is unread: never a 500 for the fleet, never a failed hook."""
import pytest
from sqlalchemy import text

from tests.support.inventory import sign_in_admin
from tests.support.posture import NOW, data, fleet_states, judge, key, put_state, record, verdict, view
from ucm_console import db
from ucm_console.collector.scheduler import PERIOD
from ucm_console.posture import engine

LAST = 253402300799   # 9999-12-31T23:59:59Z
OUT_OF_RANGE = ("9999-12-31T23:59:59-23:59", "0001-01-01T00:00:00+14:00", "1969-12-31T23:59:59Z",
                LAST + 1, -1, float("inf"), float("-inf"), float("nan"), 10 ** 30)


def test_epoch_and_iso_keep_to_the_range():
    assert engine.epoch("9999-12-31T23:59:59Z") == LAST and engine.epoch(0) == 0
    assert engine.iso(LAST) == "9999-12-31T23:59:59+00:00" and engine.iso(0) == "1970-01-01T00:00:00+00:00"
    for value in OUT_OF_RANGE:
        assert engine.epoch(value) is None, value
    for seconds in (LAST + 1, -1, None):
        assert engine.iso(seconds) is None, seconds


@pytest.mark.parametrize("value", OUT_OF_RANGE[:5])
def test_each_field_out_of_range_is_unread(value):
    posture = judge(view(answer=data(**{"cas.next_expiry": value})))
    assert verdict(posture, "expiry") == ("unread", "cas_not_read")
    posture = judge(view(answer=data(**{"backup.last_archive_at": value})))
    assert verdict(posture, "backup") == ("unread", "backup_not_read")
    k = key()
    k["expires_at"] = value
    codes = [(f["verdict"], f["code"]) for f in judge(k=k)["dimensions"]["link"]["findings"]]
    assert ("unread", "key_not_read") in codes and ("ok", "link_ok") not in codes


def test_certificate_out_of_range_is_unread():
    posture = engine.evaluate(view(), key(), LAST + 1, {"hours": 168, "label": None}, {"stable": "3.5"}, NOW)
    assert ("unread", "tls_not_read") in [(f["verdict"], f["code"]) for f in posture["dimensions"]["link"]["findings"]]


@pytest.fixture
def admin(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    fleet_states(fleet)
    return sign_in_admin(auth)


def test_a_date_out_of_range_spares_the_fleet_and_the_hook(admin):
    app = admin.env.app
    put_state(app, 1, answer=data(**{"cas.next_expiry": "9999-12-31T23:59:59-23:59",
                                     "backup.last_archive_at": "0001-01-01T00:00:00+14:00"}))
    put_state(app, 2)
    with db.engine_of(app).begin() as conn:
        conn.execute(text("UPDATE instances SET key_expires_at = '0001-01-01T00:00:00+14:00' WHERE id = 2"))
    record(app, 1)
    record(app, 2)
    with db.engine_of(app).connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM causes WHERE instance_id IN (1, 2)")).scalar_one() == 0
    for route in ("/api/v1/posture/overview", "/api/v1/posture/expiry?horizon=365", "/api/v1/posture/backups",
                  "/api/v1/posture/instances/1", "/api/v1/posture/instances/2"):
        assert admin.browser.get(route).status_code == 200, route
    found = admin.browser.get("/api/v1/posture/instances/1").get_json()["data"]["dimensions"]
    assert (found["expiry"]["verdict"], found["backup"]["verdict"]) == ("unread", "unread")
    expiries = admin.browser.get("/api/v1/posture/expiry?horizon=365").get_json()["data"]["expiries"]
    assert {(e["instance_id"], e["kind"]) for e in expiries if e["instance_id"] in (1, 2)} == {
        (1, "console_key"), (1, "tls_certificate"), (2, "tls_certificate")}


@pytest.mark.parametrize("counts, expected", [
    ({"cas.expiring_90_days": 2}, ("action", "ca_expiring_critical")),
    ({"cas.expiring_90_days": 0, "cas.expiring_365_days": 1}, ("watch", "ca_expiring_warning")),
])
def test_unreadable_next_expiry_never_hides_a_count(counts, expected):
    posture = judge(view(answer=data(**{"cas.next_expiry": "garbage", **counts})))
    assert verdict(posture, "expiry") == expected
