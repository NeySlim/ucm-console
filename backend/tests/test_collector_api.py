"""Routes of the collector: poll now (limited, audited), its status, and nothing outside the caller's scope."""
import json

import pytest
from sqlalchemy import text

from tests.support import audit as journal
from tests.support.collector import make_collector, state, state_requests
from tests.support.fleet import FLEET
from tests.support.operators import as_operator
from tests.support.scope_probe import assert_no_leak
from ucm_console import db, rbac

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def _signed_in(auth, role, username):
    oid, secret = auth.operator(username, role=role)
    with db.engine_of(auth.app).begin() as conn:
        rbac.write_scope(conn, oid, rbac.Scope("all"))
    browser = auth.browser("10.0.0.7")
    auth.sign_in(browser, username, secret)
    return browser


def _requests(app):
    with db.engine_of(app).connect() as conn:
        return conn.execute(text("SELECT instance_id, requested_at FROM poll_requests")).all()


def test_poll_now_is_rate_limited_and_audited(admin, fake_instance, enrolled, collector):
    clock = admin.env.clock
    operator = _signed_in(admin.env, "fleet_operator", "olga")
    collector.step()
    collector.drain()
    # its first poll is somewhere in the period, not yet
    assert state(admin.env.app, enrolled) is None

    first = operator.post(f"/api/v1/instances/{enrolled}/poll")
    assert first.status_code == 202, first.get_json()
    again = operator.post(f"/api/v1/instances/{enrolled}/poll")
    assert again.status_code == 429 and again.get_json()["error"]["code"] == "too_many_requests"
    assert again.headers["Retry-After"] == "10"
    clock.advance(9)
    assert operator.post(f"/api/v1/instances/{enrolled}/poll").status_code == 429
    clock.advance(1)
    assert operator.post(f"/api/v1/instances/{enrolled}/poll").status_code == 202
    written = [(e["action"], e["result"], e["instance_id"]) for e in journal.entries(admin.env.app)
               if e["action"] == "poll_requested"]
    assert written == [("poll_requested", "ok", str(enrolled)), ("poll_requested", "refused", str(enrolled)),
                       ("poll_requested", "refused", str(enrolled)), ("poll_requested", "ok", str(enrolled))]

    # the collector polls it at its next step
    collector.step()
    collector.drain()
    assert state(admin.env.app, enrolled)["state"] == "up"


def test_viewer_cannot_poll_now(admin, fake_instance, enrolled):
    viewer = _signed_in(admin.env, "fleet_viewer", "vic")
    resp = viewer.post(f"/api/v1/instances/{enrolled}/poll")
    assert (resp.status_code, resp.get_json()["error"]["code"]) == (403, "forbidden")
    assert _requests(admin.env.app) == []
    assert viewer.get(f"/api/v1/instances/{enrolled}/state").status_code == 200


def test_collector_status_late_after_three_periods(admin, fake_instance, enrolled, app, auth):
    viewer = _signed_in(auth, "fleet_viewer", "vic")
    status = viewer.get("/api/v1/collector").get_json()["data"]
    assert status["state"] == "stopped" and status["last_round_at"] is None and status["period_seconds"] == 60
    assert status["instances"] == {"answering": 0, "total": 1}

    collector = make_collector(app, auth.clock)
    try:
        collector.step()
        collector.due[enrolled] = auth.clock()
        collector.step()
        collector.drain()
        status = viewer.get("/api/v1/collector").get_json()["data"]
        assert status["state"] == "running" and status["last_round_at"]
        assert status["instances"] == {"answering": 1, "total": 1}

        # the holder renews its lease but no full round happened for three periods
        with db.engine_of(app).begin() as conn:
            conn.execute(text("UPDATE collector_lease SET last_round_at = last_round_at - :d"),
                         {"d": 3 * 60 * 1000 - 10_000})
        assert viewer.get("/api/v1/collector").get_json()["data"]["state"] == "running"
        with db.engine_of(app).begin() as conn:
            conn.execute(text("UPDATE collector_lease SET last_round_at = last_round_at - 11000"))
        assert viewer.get("/api/v1/collector").get_json()["data"]["state"] == "late"
    finally:
        collector.close()
    # released: nobody holds it
    assert viewer.get("/api/v1/collector").get_json()["data"]["state"] == "stopped"


def _states_for_the_fleet(app):
    with db.engine_of(app).begin() as conn:
        for ident, *_ in FLEET:
            conn.execute(text("UPDATE instances SET api_key_sealed = 'sealed' WHERE id = :i"), {"i": ident})
            conn.execute(text(
                "INSERT INTO instance_state (instance_id, state, cause, since, last_poll_at, last_answer_at, failures, "
                "identity, data, revision) VALUES (:i, 'up', 'ok', 1, 1, 1, 0, 'confirmed', :d, 0)"),
                {"i": ident, "d": json.dumps({"version": "3.5", "mode": {"ha": False}})})
            conn.execute(text("INSERT INTO state_transitions (instance_id, at, from_state, to_state, cause) "
                              "VALUES (:i, :t, 'pending', 'up', 'ok')"), {"i": ident, "t": 1_799_999_000})


def test_no_leak_on_each_route(fleet, auth):
    _states_for_the_fleet(fleet)
    client = fleet.test_client()
    routes = {r.rule for r in fleet.url_map.iter_rules() if r.endpoint.startswith("collector.")}
    assert routes == {"/api/v1/collector", "/api/v1/instances/<int:instance_id>/state",
                      "/api/v1/instances/<int:instance_id>/history", "/api/v1/instances/<int:instance_id>/poll"}
    for role in ("fleet_viewer", "fleet_operator"):
        for label in ("env:production", "client:acme"):
            assert_no_leak(client, "/api/v1/collector", label=label, role=role)
            assert_no_leak(client, "/api/v1/instances/2/state", label=label, role=role)
            assert_no_leak(client, "/api/v1/instances/2/history", label=label, role=role)
    auth.clock.advance(60)
    assert_no_leak(client, "/api/v1/instances/2/poll", method="POST", label="client:acme", role="fleet_operator")
    # a hidden instance answers like an unknown one, on each instance route
    browser = as_operator(fleet.test_client(), "fleet_operator", operator_id=_probe_id(fleet))
    for path in ("/api/v1/instances/3/state", "/api/v1/instances/3/history"):
        assert browser.get(path).status_code == browser.get(path.replace("/3/", "/999/")).status_code == 404
    assert browser.post("/api/v1/instances/3/poll").status_code == 404
    assert browser.post("/api/v1/instances/999/poll").status_code == 404


def _probe_id(app):
    with db.engine_of(app).connect() as conn:
        return conn.execute(text("SELECT id FROM operators WHERE username = 'scope-probe'")).scalar_one()


def _skewed(app, clock, offset):
    """A collector whose clock is `offset` seconds away from the web server's."""
    return make_collector(app, lambda: clock() + offset)


def _polls(collector, fake, steps=4):
    seen = len(state_requests(fake))
    for _ in range(steps):
        collector.step()
        assert collector.drain(10)
    return len(state_requests(fake)) - seen


@pytest.mark.parametrize("offset", [3600, -3600], ids=["collector_ahead", "collector_behind"])
def test_poll_now_is_served_once_whatever_the_clocks(admin, fake_instance, enrolled, app, offset):
    operator = _signed_in(admin.env, "fleet_operator", "olga")
    collector = _skewed(app, admin.env.clock, offset)
    try:
        collector.step()
        collector.due[enrolled] = collector.clock()
        assert _polls(collector, fake_instance, 1) == 1
        for _ in range(2):
            admin.env.clock.advance(10)
            assert operator.post(f"/api/v1/instances/{enrolled}/poll").status_code == 202
            # served at the next step, then never again for the same request
            assert _polls(collector, fake_instance) == 1
        assert [r[1] for r in _requests(app)] == [admin.env.clock()]
    finally:
        collector.close()


def test_poll_now_during_a_poll_is_not_lost(admin, fake_instance, enrolled, collector):
    operator = _signed_in(admin.env, "fleet_operator", "olga")
    collector.step()
    fake_instance.respond(delay=1)
    collector.due[enrolled] = collector.clock()
    collector.step()
    assert enrolled in collector.inflight
    # asked in the same second the poll started: the poll in flight does not serve it
    assert operator.post(f"/api/v1/instances/{enrolled}/poll").status_code == 202
    assert collector.drain(10)
    fake_instance.respond()
    assert _polls(collector, fake_instance) == 1

    # a request made while the poll serving the previous one is in flight stays for the next step
    fake_instance.respond(delay=1)
    admin.env.clock.advance(10)
    assert operator.post(f"/api/v1/instances/{enrolled}/poll").status_code == 202
    collector.step()
    assert enrolled in collector.inflight
    admin.env.clock.advance(10)
    assert operator.post(f"/api/v1/instances/{enrolled}/poll").status_code == 202
    assert collector.drain(10)
    fake_instance.respond()
    assert _polls(collector, fake_instance) == 1


def test_poll_now_with_an_unsealable_key_is_served_once(admin, fake_instance, enrolled, app):
    operator = _signed_in(admin.env, "fleet_operator", "olga")
    collector = make_collector(app, admin.env.clock)
    polled, poller = [], collector.poller
    collector.poller = lambda ident, *rest: polled.append(ident) or poller(ident, *rest)
    try:
        collector.step()
        with db.engine_of(app).begin() as conn:
            conn.execute(text("UPDATE instances SET api_key_sealed = 'not-a-sealed-key' WHERE id = :i"),
                         {"i": enrolled})
        assert operator.post(f"/api/v1/instances/{enrolled}/poll").status_code == 202
        assert _polls(collector, fake_instance) == 0
        # the request is withdrawn, not tried again at every step, and the state says why
        assert polled == [enrolled]
        with db.engine_of(app).connect() as conn:
            assert conn.execute(text("SELECT token FROM poll_requests")).scalar_one() is None
        view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
        assert view["state"] == "pending" and view["last_poll_at"]
        assert view["key"]["flags"] == [{"code": "key_unsealable"}] and "unsealed" in view["detail"]
    finally:
        collector.close()
