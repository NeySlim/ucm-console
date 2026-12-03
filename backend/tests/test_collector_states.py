"""Each answer of an instance gives its state; a transition per change; the last state is kept with its age."""
import pytest

from tests.support.collector import poll, state, transitions
from tests.support.fake_instance import make_certificate, state_answer

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def _late_node(fake):
    fake.case = "system_instance_ha"
    mode = state_answer("system_instance_ha")["mode"]
    mode["nodes"][1]["stale"] = True
    fake.respond(set={"mode": mode})


def _health(status):
    def set_up(fake):
        health = state_answer()["health"]
        health["status"] = status
        fake.respond(set={"health": health})
    return set_up


# (name, what the fake instance does, polls, state, cause)
CASES = [
    ("up", lambda f: None, 1, "up", "ok"),
    ("degraded", _health("degraded"), 1, "degraded", "healthDegraded"),
    ("node_late", _late_node, 1, "degraded", "nodeLate"),
    ("maintenance", lambda f: setattr(f, "case", "system_instance_ha_maintenance"), 1, "maintenance", "maintenance"),
    ("safe_mode", lambda f: f.respond(status=503), 1, "safe_mode", "503"),
    ("down", lambda f: f.respond(close=True), 3, "down", "down"),
    ("unauthorized", lambda f: f.respond(status=401), 1, "auth_failed", "401"),
    ("key_network", lambda f: f.respond(status="403network"), 1, "auth_failed", "403network"),
    ("allowlist", lambda f: f.respond(status="403allowlist"), 1, "auth_failed", "403allowlist"),
    ("tls_mismatch", lambda f: f.set_certificate(make_certificate()), 1, "tls_mismatch", "tlsMismatch"),
    ("identity_changed", lambda f: f.respond(set={"instance_id": "f" * 32}), 1, "identity_changed",
     "identityChanged"),
    ("no_route", lambda f: f.respond(status=404), 1, "unsupported", "noRoute"),
    ("schema", lambda f: f.respond(set={"schema_version": 2}), 1, "unsupported", "schema"),
]


@pytest.mark.parametrize("name,set_up,polls,expected,cause", CASES, ids=[c[0] for c in CASES])
def test_state_for_each_answer(admin, fake_instance, enrolled, collector, name, set_up, polls, expected, cause):
    # nothing read yet: pending
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert (view["state"], view["fresh"], view["data"]) == ("pending", False, None)

    set_up(fake_instance)
    for _ in range(polls):
        admin.env.clock.advance(60)
        poll(collector, enrolled)
    kept = state(admin.env.app, enrolled)
    assert (kept["state"], kept["cause"]) == (expected, cause)
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert (view["state"], view["cause"]) == (expected, cause)
    assert transitions(admin.env.app, enrolled)[-1]["to_state"] == expected


def test_down_needs_three_failures(admin, fake_instance, enrolled, collector):
    poll(collector, enrolled)
    fake_instance.respond(close=True)
    for expected in ("up", "up", "down"):
        admin.env.clock.advance(60)
        poll(collector, enrolled)
        assert state(admin.env.app, enrolled)["state"] == expected


def test_down_counts_only_connection_failures(admin, fake_instance, enrolled, collector):
    # safe mode answers: they do not bring `down` closer
    for behaviour, expected in (({"status": 503}, "safe_mode"), ({"status": 503}, "safe_mode"),
                                ({"close": True}, "safe_mode"), ({"close": True}, "safe_mode"),
                                ({"status": 503}, "safe_mode"), ({"close": True}, "safe_mode"),
                                ({"close": True}, "safe_mode"), ({"close": True}, "down")):
        fake_instance.respond(**behaviour)
        admin.env.clock.advance(60)
        poll(collector, enrolled)
        assert state(admin.env.app, enrolled)["state"] == expected, behaviour
    kept = state(admin.env.app, enrolled)
    assert (kept["failures"], kept["connect_failures"]) == (8, 3)


def test_transition_written_once_per_change(admin, fake_instance, enrolled, collector):
    for behaviour in ({}, {}, {}, {"status": 401}, {"status": 401}, {}, {}):
        fake_instance.respond(**behaviour)
        admin.env.clock.advance(60)
        poll(collector, enrolled)
    moves = [(t["from_state"], t["to_state"], t["cause"]) for t in transitions(admin.env.app, enrolled)]
    assert moves == [("pending", "up", "ok"), ("up", "auth_failed", "401"), ("auth_failed", "up", "ok")]
    history = admin.browser.get(f"/api/v1/instances/{enrolled}/history").get_json()["data"]
    assert [(t["from"], t["to"]) for t in history["transitions"]] == [
        ("auth_failed", "up"), ("up", "auth_failed"), ("pending", "up")]


def test_last_known_state_is_kept_with_its_age(admin, fake_instance, enrolled, collector):
    clock = admin.env.clock
    poll(collector, enrolled)
    answered_at = clock.t
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert view["fresh"] is True and view["age_seconds"] == 0
    assert view["data"]["instance_id"] == state_answer()["instance_id"]

    fake_instance.respond(close=True)
    for _ in range(3):
        clock.advance(60)
        poll(collector, enrolled)
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert view["state"] == "down" and view["failures"] == 3
    # the values of the last answer stay, with their age, never as fresh
    assert view["data"] == state(admin.env.app, enrolled)["data"]
    assert view["data"]["version"] == state_answer()["version"]
    assert view["data"]["health"]["status"] == "ok"
    assert view["age_seconds"] == clock.t - answered_at == 180
    assert view["fresh"] is False
    assert view["last_answer_at"] != view["last_poll_at"]


def test_kept_state_is_the_contract_only(admin, fake_instance, enrolled, collector):
    health = state_answer()["health"]
    health["checks"]["database"] = {"status": "error", "message": "boom\x1b[31m\nred", "secret": "x"}
    health["status"] = "degraded"
    fake_instance.respond(set={"extra": "not in the contract", "health": health, "update_channel": "s" * 5000})
    poll(collector, enrolled)
    data = state(admin.env.app, enrolled)["data"]
    assert "extra" not in data
    assert data["health"]["checks"]["database"] == {"status": "error", "message": "boom\\nred"}
    assert len(data["update_channel"]) <= 200
