"""The verdict table: one case per rule and per edge of each threshold; the engine is a pure function."""
import copy
import json

import pytest

from tests.support.posture import DAY, NOW, data, judge, key, verdict, view
from ucm_console.posture import rules


CASES = [
    # availability
    ("up", dict(state=view("up")), "availability", ("ok", "up")),
    ("degraded", dict(state=view("degraded")), "availability", ("watch", "degraded")),
    ("maintenance", dict(state=view("maintenance")), "availability", ("watch", "maintenance")),
    ("safe mode", dict(state=view("safe_mode", fresh=False)), "availability", ("action", "safe_mode")),
    ("down", dict(state=view("down", fresh=False)), "availability", ("action", "down")),
    # console link
    ("auth failed", dict(state=view("auth_failed", fresh=False)), "link", ("action", "link_auth_failed")),
    ("tls mismatch", dict(state=view("tls_mismatch", fresh=False)), "link", ("action", "link_tls_mismatch")),
    ("identity changed", dict(state=view("identity_changed", fresh=False)), "link",
     ("action", "link_identity_changed")),
    ("key at 13 days", dict(k=key(13)), "link", ("watch", "key_expires_soon")),
    ("key at 14 days", dict(k=key(14)), "link", ("ok", "link_ok")),
    ("key at 15 days", dict(k=key(15)), "link", ("ok", "link_ok")),
    ("TLS at 44 days", dict(certificate_days=44), "link", ("watch", "tls_expires_soon")),
    ("TLS at 45 days", dict(certificate_days=45), "link", ("ok", "link_ok")),
    ("TLS at 46 days", dict(certificate_days=46), "link", ("ok", "link_ok")),
    ("key without expiry", dict(k=key(None, flags=("key_no_expiry",))), "link", ("watch", "key_no_expiry")),
    ("key without network", dict(k=key(flags=("key_no_network",))), "link", ("watch", "key_no_network")),
    ("3.1 to 3.4, warning off", dict(k=key(generation="legacy")), "link", ("ok", "link_ok")),
    ("3.1 to 3.4, warning on", dict(k=key(generation="legacy"), legacy_warning=True), "link",
     ("watch", "legacy_instance")),
    # CA expiries, read in the instance's counts
    ("CA within 90 days", dict(state=view(answer=data(**{"cas.expiring_90_days": 1, "cas.expiring_365_days": 1}))),
     "expiry", ("action", "ca_expiring_critical")),
    ("CA within 365 days", dict(state=view(answer=data(**{"cas.expiring_365_days": 1}))), "expiry",
     ("watch", "ca_expiring_warning")),
    ("CA far", dict(), "expiry", ("ok", "ca_ok")),
    # backup
    ("not scheduled", dict(state=view(answer=data(**{"backup.scheduled": False}))), "backup",
     ("action", "backup_not_scheduled")),
    ("last run failed", dict(state=view(answer=data(**{"backup.last_outcome": "failed"}))), "backup",
     ("action", "backup_failed")),
    ("objective minus one hour",
     dict(state=view(answer=data(**{"backup.last_archive_at": "2027-01-14T09:00:00Z"})), objective_hours=24),
     "backup", ("ok", "backup_ok")),
    ("objective plus one hour",
     dict(state=view(answer=data(**{"backup.last_archive_at": "2027-01-14T07:00:00Z"})), objective_hours=24),
     "backup", ("watch", "backup_too_old")),
    # version, in builds behind the current one of the channel
    ("current", dict(), "version", ("ok", "version_current")),
    ("one build behind", dict(current={"stable": "3.6"}), "version", ("watch", "version_behind")),
    ("two builds behind", dict(current={"stable": "3.7"}), "version", ("action", "version_behind")),
    ("older Major", dict(current={"stable": "4.0"}), "version", ("action", "version_older_major")),
    ("unsupported", dict(state=view("unsupported", fresh=False)), "version", ("action", "version_unsupported")),
    # compliance
    ("FIPS asked and active", dict(state=view(answer=data(**{"fips": {"requested": True, "active": True}}))),
     "compliance", ("ok", "fips_active")),
    ("FIPS asked, inactive", dict(state=view(answer=data(**{"fips": {"requested": True, "active": False}}))),
     "compliance", ("action", "fips_inactive")),
    ("FIPS not asked", dict(), "compliance", ("ok", "fips_not_requested")),
]


def test_now_is_where_the_table_expects_it():
    # the backup cases above are written for NOW = 2027-01-15T08:00:00Z
    assert NOW == 1_800_000_000 and data()["backup"]["last_archive_at"] == "2027-01-15T07:00:00Z"


@pytest.mark.parametrize("name,inputs,dimension,expected", CASES, ids=[c[0] for c in CASES])
def test_verdict_table(name, inputs, dimension, expected):
    assert verdict(judge(**inputs), dimension) == expected


def test_thresholds_are_the_named_ones():
    assert (rules.KEY_WATCH_DAYS, rules.TLS_WATCH_DAYS) == (14, 45)
    assert (rules.CA_EXPIRY_CRITICAL_DAYS, rules.CA_EXPIRY_WARNING_DAYS) == (90, 365)
    assert rules.DEFAULT_BACKUP_HOURS == 168 and rules.PRESET_OBJECTIVES == {"env:production": 24}
    assert judge()["worst"] == "ok"


def test_every_verdict_carries_a_phrase():
    for _, inputs, _, _ in CASES:
        for dimension, found in judge(**inputs)["dimensions"].items():
            assert found["verdict"] in rules.VERDICTS and found["code"], (dimension, found)
            assert isinstance(found["params"], dict)
            json.dumps(found)


def test_engine_is_pure():
    state, k = view("degraded", answer=data(**{"backup.last_outcome": "failed"})), key(20)
    frozen = copy.deepcopy((state, k))
    first = judge(state, k=k, certificate_days=100, objective_hours=24, current={"stable": "3.7"})
    assert judge(state, k=k, certificate_days=100, objective_hours=24, current={"stable": "3.7"}) == first
    # it changes nothing it was given
    assert (state, k) == frozen
    # the clock is its parameter: the same key judged a week later is due
    assert verdict(first, "link") == ("ok", "link_ok")
    later = judge(state, k=k, certificate_days=100, objective_hours=24, current={"stable": "3.7"},
                  now=NOW + 7 * DAY)
    assert verdict(later, "link") == ("watch", "key_expires_soon")
    assert later["dimensions"]["link"]["params"]["days"] == 13
