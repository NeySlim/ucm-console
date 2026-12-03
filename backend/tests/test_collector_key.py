"""Once an hour the collector reads its key again: expiry and scopes refreshed, anything wider flagged, never erased."""
import json

from tests.support.collector import instance, poll, state
from tests.support.fake_instance import FakeInstance

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")

LIST = "/api/v2/account/apikeys"
VERIFY = "/api/v2/auth/verify"


def _verifies(fake):
    return [r for r in fake.requests() if r[1] == VERIFY]


def test_key_expiry_and_scopes_are_refreshed(admin, fake_instance, enrolled, collector):
    clock = admin.env.clock
    poll(collector, enrolled)
    read = len(_verifies(fake_instance))
    fake_instance.expires_at = "2028-03-01T00:00:00Z"
    fake_instance.permissions = ("read:instance", "write:backups")
    fake_instance.allowed_networks = ["10.0.0.0/8"]
    clock.advance(1800)
    poll(collector, enrolled)
    # within the hour: not read again
    assert len(_verifies(fake_instance)) == read
    assert instance(admin.env.app, enrolled)["key_expires_at"] == "2027-11-26T10:00:00Z"

    clock.advance(1800)
    poll(collector, enrolled)
    assert len(_verifies(fake_instance)) == read + 1
    row = instance(admin.env.app, enrolled)
    assert row["key_expires_at"] == "2028-03-01T00:00:00Z"
    assert json.loads(row["key_scopes"]) == ["read:instance", "write:backups"]
    assert json.loads(row["key_networks"]) == ["10.0.0.0/8"]
    assert state(admin.env.app, enrolled)["key_checked_at"] == clock.t
    shown = admin.browser.get(f"/api/v1/instances/{enrolled}").get_json()["data"]
    assert shown["key_expires_at"] == "2028-03-01T00:00:00Z"


def test_wider_scope_is_flagged(admin, fake_instance, enrolled, collector):
    fake_instance.permissions = ("read:instance", "admin:system")
    poll(collector, enrolled)
    kept = state(admin.env.app, enrolled)
    assert {"code": "key_too_wide", "scopes": ["admin:system"]} in kept["key_flags"]
    # flagged, not erased: the instance is still polled with it
    row = instance(admin.env.app, enrolled)
    assert row["api_key_sealed"] and json.loads(row["key_scopes"]) == ["read:instance", "admin:system"]
    assert kept["state"] == "up"
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert "key_too_wide" in [f["code"] for f in view["key"]["flags"]]


def test_unknown_sibling_key_is_flagged_on_legacy_only(admin, fake_instance, enrolled, collector, loopback_seam):
    poll(collector, enrolled)
    assert "unknown_key" not in [f["code"] for f in state(admin.env.app, enrolled)["key_flags"]]
    with FakeInstance(("b.instance.test",), generation="legacy") as legacy:
        loopback_seam.add("b.instance.test", legacy)
        legacy.respond(set={"instance_id": "b" * 32})
        old = admin.added(legacy, name="old", url="https://b.instance.test")["id"]
        poll(collector, old)
        flags = state(admin.env.app, old)["key_flags"]
        assert {"code": "unknown_key", "key_prefixes": ["ucm_ak_ZZZZ"]} in flags
        assert "legacy_instance" in [f["code"] for f in flags]
        assert instance(admin.env.app, old)["api_key_sealed"]


def test_recent_instance_never_gets_a_list_request(admin, fake_instance, enrolled, collector):
    for _ in range(3):
        poll(collector, enrolled)
        admin.env.clock.advance(3600)
    assert len(_verifies(fake_instance)) >= 1 + 3
    assert [r for r in fake_instance.requests() if r[1] == LIST] == []


def test_lost_scope_is_auth_failed_with_its_flag_never_down(admin, fake_instance, enrolled, collector):
    # the owner was demoted on UCM: the state route answers 403 "Insufficient permissions"
    poll(collector, enrolled)
    fake_instance.permissions = ("write:backups",)
    for _ in range(5):
        admin.env.clock.advance(60)
        poll(collector, enrolled)
        kept = state(admin.env.app, enrolled)
        assert (kept["state"], kept["cause"]) == ("auth_failed", "keyMissingScope")
        assert kept["connect_failures"] == 0
        assert {"code": "key_missing_scope", "scopes": ["read:instance"]} in kept["key_flags"]
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert "key_missing_scope" in [f["code"] for f in view["key"]["flags"]]
    posture = admin.browser.get(f"/api/v1/posture/instances/{enrolled}").get_json()["data"]
    link = posture["dimensions"]["link"]
    assert (link["verdict"], link["code"]) == ("action", "link_auth_failed")
    # the scope given back: up again, the flag gone at once
    fake_instance.permissions = ("read:instance",)
    admin.env.clock.advance(60)
    poll(collector, enrolled)
    kept = state(admin.env.app, enrolled)
    assert kept["state"] == "up"
    assert "key_missing_scope" not in [f["code"] for f in kept["key_flags"]]


def test_other_state_refusal_is_auth_failed_never_down(admin, fake_instance, enrolled, collector):
    # a 403 the key read again does not explain: still an answer, never a connection failure
    poll(collector, enrolled)
    fake_instance.respond(state_refused=True)
    for _ in range(4):
        admin.env.clock.advance(60)
        poll(collector, enrolled)
    kept = state(admin.env.app, enrolled)
    assert (kept["state"], kept["cause"], kept["connect_failures"]) == ("auth_failed", "invalid", 0)
    assert "key_missing_scope" not in [f["code"] for f in kept["key_flags"]]


def test_scope_given_back_after_down_drops_the_flag_at_once(admin, fake_instance, enrolled, collector):
    # refused, then unreachable: the first answer with the scope back still reads the key again
    poll(collector, enrolled)
    fake_instance.permissions = ("write:backups",)
    admin.env.clock.advance(60)
    poll(collector, enrolled)
    fake_instance.respond(close=True)
    for _ in range(3):
        admin.env.clock.advance(60)
        poll(collector, enrolled)
    assert state(admin.env.app, enrolled)["state"] == "down"
    fake_instance.permissions = ("read:instance",)
    fake_instance.respond()
    admin.env.clock.advance(60)
    poll(collector, enrolled)
    kept = state(admin.env.app, enrolled)
    assert kept["state"] == "up"
    assert "key_missing_scope" not in [f["code"] for f in kept["key_flags"]]
