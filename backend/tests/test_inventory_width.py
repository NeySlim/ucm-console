"""How wide the console's key may be: read:instance required, a short list admitted, everything else refused."""
import datetime

import pytest
from sqlalchemy import text

from tests.support import audit as journal
from ucm_console import db
from ucm_console.instance_client import KeyReading
from ucm_console.inventory import width

pytest_plugins = ("tests.support.loopback", "tests.support.inventory")

REFUSED = (
    "*", "admin:*", "admin:settings", "write:settings", "read:apikeys", "write:apikeys",
    # a wildcard of each family: action, resource, and the ones that cover read:instance itself
    "read:*", "write:*", "delete:*", "*:settings", "*:apikeys", "*:instance", "admin:system", "write:instance",
)


def _count(app):
    with db.engine_of(app).connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM instances")).scalar_one()


def _codes(data):
    return [w["code"] for w in data["warnings"]]


@pytest.mark.parametrize("scope", REFUSED)
def test_refused_scopes(admin, fake_instance, scope):
    fake_instance.permissions = ("read:instance", "write:backups", scope)
    resp = admin.add(fake_instance)
    assert resp.status_code == 400
    error = resp.get_json()["error"]
    assert error["code"] == "keyTooWide" and error["scopes"] == [scope]
    assert scope in error["message"] and fake_instance.api_key not in resp.get_data(as_text=True)
    assert "read:instance alone, or with the Instance management (fleet console) preset if the console starts backups and updates" in error["message"]
    assert _count(admin.env.app) == 0
    entry = journal.entries(admin.env.app)[-1]
    assert (entry["action"], entry["result"]) == ("instance_added", "refused")
    assert entry["details"]["scopes"] == [scope] and entry["details"]["key_prefix"] == fake_instance.key_prefix


def test_missing_read_instance_is_refused(admin, fake_instance):
    fake_instance.permissions = ("write:backups",)
    error = admin.add(fake_instance).get_json()["error"]
    assert error["code"] == "keyMissingScope" and error["scopes"] == ["read:instance"]


def test_minimal_key_is_accepted(admin, fake_instance):
    fake_instance.allowed_networks = ["198.51.100.20/32"]
    data = admin.added(fake_instance)
    assert data["key_scopes"] == ["read:instance"] and data["key_networks"] == ["198.51.100.20/32"]
    assert _codes(data) == []


def test_backup_and_update_scopes_are_accepted(admin, fake_instance):
    fake_instance.permissions = ("read:instance", "write:backups", "write:updates")
    fake_instance.allowed_networks = ["198.51.100.20/32"]
    data = admin.added(fake_instance)
    assert data["key_scopes"] == ["read:instance", "write:backups", "write:updates"]
    assert _codes(data) == []


def test_read_settings_is_accepted_with_a_warning(admin, fake_instance):
    fake_instance.permissions = ("read:instance", "read:settings", "write:backups", "write:updates")
    fake_instance.allowed_networks = ["198.51.100.20/32"]
    data = admin.added(fake_instance)
    assert _codes(data) == ["read_settings"]
    assert journal.entries(admin.env.app)[-1]["details"]["warnings"] == ["read_settings"]


def _reading(networks=("198.51.100.20/32",), expires_at="2099-01-01T00:00:00Z", generation="recent"):
    return KeyReading(generation=generation, scopes=("read:instance",), key_id=7, found=True, expires_at=expires_at,
                      key_prefix="ucm_ak_abcde", allowed_networks=networks, list_forbidden=False, certificate=None)


def test_warnings_for_no_network_no_expiry_near_expiry(admin, fake_instance):
    now = 1_800_000_000
    iso = lambda days: datetime.datetime.fromtimestamp(now + days * 86400, datetime.UTC).isoformat()  # noqa: E731
    assert width.judge(_reading(), False, now).warnings == ()
    assert [w["code"] for w in width.judge(_reading(networks=()), False, now).warnings] == ["key_no_network"]
    assert [w["code"] for w in width.judge(_reading(networks=None), False, now).warnings] == ["key_no_network"]
    assert [w["code"] for w in width.judge(_reading(expires_at=None), False, now).warnings] == ["key_no_expiry"]
    soon = width.judge(_reading(expires_at=iso(5)), False, now).warnings
    assert soon == ({"code": "key_expires_soon", "expires_at": iso(5), "days": 5},)
    assert width.judge(_reading(expires_at=iso(15)), False, now).warnings == ()
    assert [w["code"] for w in width.judge(_reading(), True, now).warnings] == ["ha_trusted_proxies"]
    # through the route, at the console's clock
    fake_instance.expires_at = iso(3)
    data = admin.added(fake_instance)
    assert _codes(data) == ["key_no_network", "key_expires_soon"]
    assert data["key_expires_at"] == iso(3)


def test_never_expiring_key_and_cluster_are_accepted_with_warnings(admin, fake_instance):
    fake_instance.expires_at = None
    fake_instance.case = "system_instance_ha"
    data = admin.added(fake_instance)
    assert _codes(data) == ["key_no_network", "key_no_expiry", "ha_trusted_proxies"]
    assert data["ha"] is True and data["key_expires_at"] is None


def test_legacy_instance_is_accepted_with_a_warning(admin, fake_instance):
    fake_instance.generation = "legacy"
    fake_instance.key_id = 9
    data = admin.added(fake_instance)
    assert data["generation"] == "legacy" and "legacy_instance" in _codes(data)
    # the legacy key is found in the account's list by its prefix
    assert ("GET", "/api/v2/account/apikeys") in [(m, p) for m, p, _ in fake_instance.requests()]


def test_a_scope_held_on_some_cas_only_is_judged_too(admin, fake_instance):
    # UCM 3.5 names a permission limited to some CAs in ca_scopes only, never in permissions
    fake_instance.ca_scopes = {"write:certificates": [3]}
    resp = admin.add(fake_instance)
    assert resp.status_code == 400
    error = resp.get_json()["error"]
    assert error["code"] == "keyTooWide" and error["scopes"] == ["write:certificates"]
    assert _count(admin.env.app) == 0
    # one the console admits is admitted on some CAs as on all
    fake_instance.ca_scopes = {"write:backups": [3]}
    assert admin.add(fake_instance).status_code == 201


@pytest.mark.parametrize("generation", ["recent", "legacy"])
@pytest.mark.parametrize("stored", ["*", "write:apikeys"])
def test_the_scopes_stored_on_the_key_row_are_judged_too(admin, fake_instance, generation, stored):
    fake_instance.generation = generation
    fake_instance.row_permissions = ("read:instance", stored)
    resp = admin.add(fake_instance)
    assert resp.status_code == 400
    error = resp.get_json()["error"]
    assert error["code"] == "keyTooWide" and error["scopes"] == [stored]
    assert _count(admin.env.app) == 0


def test_the_view_and_the_audit_show_every_scope_judged(admin, fake_instance):
    # admitted on some CAs only, or stored only on the key's row: still shown and audited
    fake_instance.ca_scopes = {"write:backups": [3]}
    fake_instance.row_permissions = ("read:instance", "write:updates")
    data = admin.added(fake_instance)
    judged = ["read:instance", "write:backups", "write:updates"]
    assert data["key_scopes"] == judged
    assert admin.browser.get(f"/api/v1/instances/{data['id']}").get_json()["data"]["key_scopes"] == judged
    assert journal.entries(admin.env.app)[-1]["details"]["scopes"] == judged
    resp = admin.browser.put(f"/api/v1/instances/{data['id']}/key", json={"api_key": fake_instance.api_key},
                             headers=admin.code())
    assert resp.status_code == 200 and resp.get_json()["data"]["key_scopes"] == judged
    entry = journal.entries(admin.env.app)[-1]
    assert entry["action"] == "key_replaced" and entry["details"]["scopes"] == judged


def test_state_refused_for_another_reason_keeps_its_diagnostic(admin, fake_instance):
    # a 403 of the state route with a key that holds read:instance is not a scope diagnostic
    fake_instance.respond(state_refused=True)
    error = admin.add(fake_instance).get_json()["error"]
    assert error["code"] == "invalid"
