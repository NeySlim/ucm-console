"""Expiries of the MVP: nearest CA end, console key, TLS certificate; within a horizon, soonest first."""
import pytest

from tests.support.inventory import sign_in_admin
from tests.support.posture import DAY, NOW, data, fleet_states, iso, put_state
from ucm_console.collector.scheduler import PERIOD


@pytest.fixture
def admin(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    fleet_states(fleet)
    return sign_in_admin(auth)


def _expiries(admin, horizon=None):
    query = "" if horizon is None else f"?horizon={horizon}"
    return admin.browser.get(f"/api/v1/posture/expiry{query}").get_json()["data"]["expiries"]


def test_kinds_of_the_mvp(admin):
    put_state(admin.env.app, 1, key_days=10, certificate_days=20,
              answer=data(**{"cas.next_expiry": iso(NOW + 5 * DAY), "cas.expiring_90_days": 1,
                             "cas.expiring_365_days": 2}))
    lines = [e for e in _expiries(admin, 30) if e["instance_id"] == 1]
    assert [(e["kind"], e["days"], e["renewal"]) for e in lines] == [
        ("ca", 4, "on_the_instance"), ("console_key", 9, "by_hand_on_the_instance"),
        ("tls_certificate", 19, "on_the_instance")]
    ca = lines[0]
    # counts and a date, no CA named
    assert (ca["expiring_90_days"], ca["expiring_365_days"], ca["fresh"]) == (1, 2, True)
    assert ca["expires_at"] == iso(NOW + 5 * DAY).replace("Z", "+00:00") and ca["name"] == "alpha-prod"


def test_horizon_filter(admin):
    put_state(admin.env.app, 1, key_days=60, certificate_days=200)
    put_state(admin.env.app, 2, key_days=20, certificate_days=500)
    # the state written by default holds a CA at 400 days
    assert {(e["instance_id"], e["kind"]) for e in _expiries(admin, 30)} == {(2, "console_key")}
    assert {(e["instance_id"], e["kind"]) for e in _expiries(admin, 90)} == {(1, "console_key"), (2, "console_key")}
    assert (1, "tls_certificate") in {(e["instance_id"], e["kind"]) for e in _expiries(admin, 365)}
    assert _expiries(admin) == _expiries(admin, 90)
    for bad in ("7", "x", "", "-30"):
        resp = admin.browser.get(f"/api/v1/posture/expiry?horizon={bad}")
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "invalid_horizon", bad


def test_soonest_first(admin):
    put_state(admin.env.app, 3, key_days=50, certificate_days=40)
    put_state(admin.env.app, 4, key_days=-2, certificate_days=10)
    put_state(admin.env.app, 5, key_days=30, certificate_days=60)
    lines = [(e["instance_id"], e["kind"], e["days"]) for e in _expiries(admin, 90) if e["instance_id"] in (3, 4, 5)]
    assert lines == [(4, "console_key", -3), (4, "tls_certificate", 9), (5, "console_key", 29),
                     (3, "tls_certificate", 39), (3, "console_key", 49), (5, "tls_certificate", 59)]


def test_horizon_tile_counts_what_the_list_shows(admin):
    # 30.5 days: beyond a horizon of 30 days, in the list as in the tile
    put_state(admin.env.app, 1, key_days=30.5)
    tiles = {h["days"]: h["entries"] for h in admin.browser.get("/api/v1/posture/overview").get_json()["data"]["horizon"]}
    for days, entries in tiles.items():
        assert entries == len(_expiries(admin, days)), days
    assert (1, "console_key") not in {(e["instance_id"], e["kind"]) for e in _expiries(admin, 30)}
