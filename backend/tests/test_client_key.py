"""Reading the console's key on both generations of UCM, and revoking it."""
import pytest

from ucm_console.instance_client import InstanceError, Target, Trust

# fake_instance, loopback_seam, seam_client
pytest_plugins = ("tests.support.loopback",)

VERIFY, STATE = "/api/v2/auth/verify", "/api/v2/system/instance"
KEYS = "/api/v2/account/apikeys"


def _pinned(fake):
    return Target("https://a.instance.test", Trust("pin", pin=fake.certificate.spki_sha256), fake.api_key)


def _paths(fake):
    return [(method, path) for method, path, _ in fake.requests()]


def test_recent_instance_is_read_through_verify_and_own_row(fake_instance, seam_client):
    fake_instance.key_id = 42
    reading = seam_client.read_key(_pinned(fake_instance))
    assert reading.generation == "recent" and reading.found
    assert reading.key_id == 42 and reading.scopes == ("read:instance",)
    assert reading.key_prefix == fake_instance.key_prefix
    assert reading.allowed_networks == () and reading.expires_at == "2027-11-26T10:00:00Z"
    assert reading.list_forbidden is False
    assert reading.certificate.spki_sha256 == fake_instance.certificate.spki_sha256
    # never the list of the account's keys on a recent instance
    assert _paths(fake_instance) == [("GET", VERIFY), ("GET", f"{KEYS}/42")]


def test_legacy_instance_is_read_through_the_list(fake_instance, seam_client):
    fake_instance.generation = "legacy"
    fake_instance.key_id = 9
    reading = seam_client.read_key(_pinned(fake_instance))
    assert reading.generation == "legacy" and reading.found
    assert reading.key_id == 9 and reading.key_prefix == fake_instance.key_prefix
    assert reading.scopes == ("read:instance",) and reading.allowed_networks == ()
    assert _paths(fake_instance) == [("GET", VERIFY), ("GET", KEYS)]


def test_legacy_list_without_the_key_is_not_found(fake_instance, seam_client):
    fake_instance.generation = "legacy"
    fake_instance.listed_prefix = "ucm_ak_other"
    reading = seam_client.read_key(_pinned(fake_instance))
    assert reading.generation == "legacy" and not reading.found
    assert reading.key_prefix is None and reading.allowed_networks is None


def test_generation_follows_the_answer_not_the_version(fake_instance, seam_client):
    fake_instance.version = "3.4"
    fake_instance.generation = "recent"
    assert seam_client.read_state(_pinned(fake_instance)).data["version"] == "3.4"
    assert seam_client.verify_key(_pinned(fake_instance)).generation == "recent"
    fake_instance.version = "3.9"
    fake_instance.generation = "legacy"
    assert seam_client.read_state(_pinned(fake_instance)).data["version"] == "3.9"
    assert seam_client.read_key(_pinned(fake_instance)).generation == "legacy"


def test_revoke_own_key(fake_instance, seam_client):
    reply = seam_client.revoke_own_key(_pinned(fake_instance), fake_instance.key_id)
    assert fake_instance.revoked == [fake_instance.key_id]
    assert reply.certificate.not_after == fake_instance.certificate.not_after
    assert _paths(fake_instance) == [("DELETE", f"{KEYS}/{fake_instance.key_id}")]


def test_unauthenticated_verify_is_401(fake_instance, seam_client):
    fake_instance.respond(body=b'{"success": true, "data": {"authenticated": false}}')
    with pytest.raises(InstanceError) as err:
        seam_client.verify_key(_pinned(fake_instance))
    assert err.value.code == "401"


def test_missing_own_row_is_a_key_diagnostic(fake_instance, seam_client):
    target = _pinned(fake_instance)
    for call in (seam_client.read_own_key, seam_client.revoke_own_key):
        with pytest.raises(InstanceError) as err:
            call(target, fake_instance.key_id + 1)
        assert err.value.code == "keyNotFound", call
    assert fake_instance.revoked == []


def test_recent_key_without_its_row_is_not_found(fake_instance, seam_client):
    fake_instance.row_missing = True
    reading = seam_client.read_key(_pinned(fake_instance))
    assert reading.generation == "recent" and not reading.found
    assert reading.key_id == fake_instance.key_id and reading.key_prefix is None


def test_no_route_is_said_of_the_state_route_only(fake_instance, seam_client):
    fake_instance.respond(status=404)
    target = _pinned(fake_instance)
    with pytest.raises(InstanceError) as err:
        seam_client.read_state(target)
    assert err.value.code == "noRoute"
    for call in (seam_client.verify_key, lambda t: seam_client.read_own_key(t, fake_instance.key_id),
                 lambda t: seam_client.revoke_own_key(t, fake_instance.key_id)):
        with pytest.raises(InstanceError) as err:
            call(target)
        assert err.value.code == "invalid" and err.value.params["status"] == 404
