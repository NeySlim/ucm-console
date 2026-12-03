"""Never "in order" on data not read: an old state, a null block or a missing field gives `unread`."""
import pytest

from tests.support.posture import data, judge, verdict, view
from ucm_console.posture import rules

NOT_FRESH = [
    ("down", False), ("auth_failed", False), ("tls_mismatch", False), ("identity_changed", False),
    ("unsupported", False), ("pending", False), ("safe_mode", False),
    # answering states whose last answer is too old
    ("up", False), ("degraded", False), ("maintenance", False),
]
# block or field taken away, and the dimension that depends on it
MISSING = [
    ("cas", None, "expiry"), ("backup", None, "backup"), ("fips", None, "compliance"), ("mode", None, "availability"),
    ("version", None, "version"), ("update_channel", None, "version"), ("cas.active", None, "expiry"),
    ("backup.scheduled", None, "backup"), ("fips.active", None, "compliance"), ("cas", "absent", "expiry"),
    ("backup", "absent", "backup"),
]


def _without(path, value):
    answer = data()
    *parents, last = path.split(".")
    node = answer
    for part in parents:
        node = node[part]
    if value == "absent":
        del node[last]
    else:
        node[last] = value
    return answer


CASES = [(f"state {s}", view(s, fresh=fresh), None) for s, fresh in NOT_FRESH] + [
    (f"{p} {v}", view(answer=_without(p, v)), d) for p, v, d in MISSING]


@pytest.mark.parametrize("name,state,dimension", CASES, ids=[c[0] for c in CASES])
def test_no_ok_without_data(name, state, dimension):
    posture = judge(state)
    assert posture["worst"] != "ok"
    if dimension is None:
        # nothing was read at the last poll: no dimension is in order, and availability and link say why
        for each, found in posture["dimensions"].items():
            assert found["verdict"] != "ok", (each, found)
        for each in ("availability", "link"):
            found = posture["dimensions"][each]
            assert found["verdict"] == "action" or found["params"].get("state") == state["state"], (each, found)
    else:
        assert posture["dimensions"][dimension]["verdict"] == "unread", posture["dimensions"][dimension]


def test_without_a_reference_version_nothing_is_called_current():
    assert verdict(judge(current={}), "version") == ("unread", "version_no_reference")


def test_revocation_is_unread_and_never_counts():
    posture = judge()
    assert verdict(posture, "revocation") == ("unread", "revocation_not_read")
    # the instance is otherwise in order: revocation does not pull it to unread
    assert posture["worst"] == "ok"
    assert "revocation" not in rules.FLEET_DIMENSIONS
    assert all(c["dimension"] != "revocation" for c in posture["causes"])
