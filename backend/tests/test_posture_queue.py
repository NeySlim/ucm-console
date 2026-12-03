"""The queue "To handle": one line per cause, actions then watches then the oldest; dates kept while a cause lasts."""
import pytest
from sqlalchemy import text

from tests.support.inventory import sign_in_admin
from tests.support.posture import NOW, data, fleet_states, iso, put_state, record
from ucm_console import db
from ucm_console.auth.guard import IDLE_MINUTES
from ucm_console.collector.scheduler import PERIOD


@pytest.fixture
def admin(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    auth.set(IDLE_MINUTES, 1440)
    fleet_states(fleet)
    return sign_in_admin(auth)


def _queue(admin):
    return admin.browser.get("/api/v1/posture/overview").get_json()["data"]["queue"]


def _causes(app, ident):
    with db.engine_of(app).connect() as conn:
        return [dict(r) for r in conn.execute(text(
            "SELECT dimension, nature, verdict, opened_at, last_seen_at, closed_at FROM causes "
            "WHERE instance_id = :i ORDER BY id"), {"i": ident}).mappings()]


def test_one_line_per_cause(admin):
    app = admin.env.app
    put_state(app, 2, flags=("key_no_network", "key_no_expiry"), key_days=None,
              answer=data(**{"backup.last_outcome": "failed"}))
    record(app, 2)
    record(app, 2)
    lines = [(q["instance_id"], q["dimension"], q["nature"], q["verdict"]) for q in _queue(admin)]
    assert lines == [(2, "backup", "backup_failed", "action"), (2, "link", "key_no_expiry", "watch"),
                     (2, "link", "key_no_network", "watch")]
    assert len(_causes(app, 2)) == 3


def test_order_by_urgency_then_age(admin, auth):
    app = admin.env.app
    # a watch opened first, then two actions an hour apart
    put_state(app, 3, answer=data(**{"cas.expiring_365_days": 1}))
    record(app, 3)
    auth.clock.advance(3600)
    put_state(app, 4, answer=data(**{"backup.scheduled": False}), at=auth.clock.t)
    record(app, 4)
    auth.clock.advance(3600)
    put_state(app, 1, answer=data(**{"fips": {"requested": True, "active": False}}), at=auth.clock.t)
    record(app, 1)
    # polled again since: still a watch, still dated from its opening
    put_state(app, 3, answer=data(**{"cas.expiring_365_days": 1}), at=auth.clock.t)
    start = NOW + 30   # after the sign-in's code
    lines = [(q["instance_id"], q["verdict"], q["since"]) for q in _queue(admin)]
    assert lines[:3] == [(4, "action", iso(start + 3600).replace("Z", "+00:00")),
                         (1, "action", iso(start + 7200).replace("Z", "+00:00")),
                         (3, "watch", iso(start).replace("Z", "+00:00"))]
    # version enters only as an action
    assert all(q["dimension"] != "version" or q["verdict"] == "action" for q in _queue(admin))


def test_version_watch_stays_out_of_the_queue(admin):
    app = admin.env.app
    put_state(app, 2, answer=data(version="3.4", **{"update.latest_version": "3.5"}))
    record(app, 2)
    assert [q for q in _queue(admin) if q["dimension"] == "version"] == []
    put_state(app, 2, answer=data(version="3.3", **{"update.latest_version": "3.5"}))
    record(app, 2)
    assert [(q["instance_id"], q["verdict"]) for q in _queue(admin) if q["dimension"] == "version"] == [
        (2, "action")]


def test_cause_keeps_its_opening_date(admin, auth):
    app = admin.env.app
    put_state(app, 2, answer=data(**{"backup.last_outcome": "failed"}))
    record(app, 2)
    opened = auth.clock.t
    auth.clock.advance(600)
    put_state(app, 2, answer=data(**{"backup.last_outcome": "failed"}), at=auth.clock.t)
    record(app, 2)
    (cause,) = _causes(app, 2)
    assert (cause["opened_at"], cause["last_seen_at"], cause["closed_at"]) == (opened, auth.clock.t, None)
    assert [q["since"] for q in _queue(admin)] == [iso(opened).replace("Z", "+00:00")]
    # a dimension not read meanwhile (instance down) neither closes nor reopens it
    put_state(app, 2, state="down", answered=False, answer=data(**{"backup.last_outcome": "failed"}))
    record(app, 2)
    assert [c["closed_at"] for c in _causes(app, 2) if c["dimension"] == "backup"] == [None]


def test_cause_closes_when_gone(admin, auth):
    app = admin.env.app
    put_state(app, 2, answer=data(**{"backup.last_outcome": "failed"}))
    record(app, 2)
    first = auth.clock.t
    auth.clock.advance(600)
    put_state(app, 2, at=auth.clock.t)
    record(app, 2)
    (cause,) = _causes(app, 2)
    assert cause["closed_at"] == auth.clock.t
    assert _queue(admin) == []
    # back again: a new cause with a new date
    auth.clock.advance(600)
    put_state(app, 2, answer=data(**{"backup.last_outcome": "failed"}), at=auth.clock.t)
    record(app, 2)
    assert [c["opened_at"] for c in _causes(app, 2)] == [first, auth.clock.t]


def test_removed_instance_takes_its_causes_along(admin):
    app = admin.env.app
    put_state(app, 2, answer=data(**{"backup.last_outcome": "failed"}))
    record(app, 2)
    with db.engine_of(app).begin() as conn:
        conn.execute(text("DELETE FROM instances WHERE id = 2"))
    assert _causes(app, 2) == []


def test_an_unread_finding_closes_nothing_in_its_dimension(admin, auth):
    app = admin.env.app
    put_state(app, 2, flags=("key_no_network",), certificate_days=10)
    record(app, 2)
    auth.clock.advance(600)
    # the TLS certificate is still read and watched; the key was not read again
    put_state(app, 2, flags=("key_check_failed",), certificate_days=10, at=auth.clock.t)
    record(app, 2)
    assert {(c["nature"], c["closed_at"]) for c in _causes(app, 2)} == {
        ("key_no_network", None), ("tls_expires_soon", None)}
