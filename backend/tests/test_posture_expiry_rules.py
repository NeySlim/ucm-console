"""CA expiries: judged on the instance's counts of active CAs, at UCM's thresholds; expired CAs never judged."""
from tests.support.posture import DAY, NOW, data, iso, judge, verdict, view


def _cas(**cas):
    base = {"total": 2, "active": 2, "expired": 0, "expiring_90_days": 0, "expiring_365_days": 0,
            "next_expiry": iso(NOW + 400 * DAY)}
    return judge(view(answer=data(cas={**base, **cas})))


def test_ca_action_from_the_ninety_day_count():
    posture = _cas(expiring_90_days=1, expiring_365_days=1, next_expiry=iso(NOW + 60 * DAY))
    found = posture["dimensions"]["expiry"]
    assert (found["verdict"], found["code"]) == ("action", "ca_expiring_critical")
    assert found["params"]["cas_expiring"] == 1
    assert found["params"]["next_expiry"] == iso(NOW + 60 * DAY).replace("Z", "+00:00")
    assert found["params"]["days"] == 60


def test_ca_watch_from_the_365_day_count():
    posture = _cas(expiring_90_days=0, expiring_365_days=1, next_expiry=iso(NOW + 200 * DAY))
    assert verdict(posture, "expiry") == ("watch", "ca_expiring_warning")
    assert posture["dimensions"]["expiry"]["params"]["days"] == 200


def test_ca_ok_when_both_counts_are_zero():
    # the console reads the counts: a near date with zero counts is not recomputed into a verdict
    assert verdict(_cas(next_expiry=iso(NOW + 30 * DAY)), "expiry") == ("ok", "ca_ok")


def test_expired_ca_does_not_keep_the_instance_red():
    posture = _cas(expired=3, total=5, active=2, next_expiry=iso(NOW + 400 * DAY))
    assert verdict(posture, "expiry") == ("ok", "ca_ok")
    # shown as information only
    assert posture["dimensions"]["expiry"]["params"]["expired"] == 3
    assert posture["worst"] == "ok"


def test_no_ca_and_no_valid_ca():
    assert verdict(_cas(total=0, active=0, next_expiry=None), "expiry") == ("ok", "no_ca")
    posture = _cas(total=2, active=0, expired=2, next_expiry=None)
    assert verdict(posture, "expiry") == ("watch", "no_valid_ca")
    assert posture["dimensions"]["expiry"]["params"]["cas_total"] == 2
