"""A key the collector could not read again is unread: never in order, and what it said last stays open."""
import pytest
from sqlalchemy import text

from tests.support.inventory import sign_in_admin
from tests.support.posture import NOW, fleet_states, judge, key, put_state, record
from ucm_console import db
from ucm_console.collector.scheduler import PERIOD


def _link(posture):
    return [(f["verdict"], f["code"]) for f in posture["dimensions"]["link"]["findings"]]


def test_a_failed_key_check_is_unread_never_ok():
    found = _link(judge(k=key(flags=("key_check_failed",))))
    assert found == [("unread", "key_not_read")]
    # nothing about the key is judged from what was not read again
    found = _link(judge(k=key(expires_in_days=5, flags=("key_check_failed",))))
    assert ("unread", "key_not_read") in found and ("ok", "link_ok") not in found


@pytest.fixture
def admin(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    fleet_states(fleet)
    return sign_in_admin(auth)


def test_a_failed_key_check_does_not_close_the_open_cause(admin, auth):
    app = admin.env.app
    put_state(app, 2, flags=("key_no_network",))
    record(app, 2)
    auth.clock.advance(600)
    put_state(app, 2, flags=("key_check_failed",), at=auth.clock.t)
    record(app, 2)
    with db.engine_of(app).connect() as conn:
        found = conn.execute(text("SELECT nature, closed_at FROM causes WHERE instance_id = 2")).all()
    assert [tuple(r) for r in found] == [("key_no_network", None)]
