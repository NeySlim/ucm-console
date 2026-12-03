"""Each failure of the instance client has its own code, one per diagnostic of the interface."""
import socket
import time

import pytest

from tests.support.fake_instance import FakeInstance, make_certificate
from ucm_console.instance_client import CODES, InstanceClient, InstanceError, Target, Trust

# fake_instance, loopback_seam, seam_client
pytest_plugins = ("tests.support.loopback",)

URL = "https://a.instance.test"


def _pinned(fake, key=None):
    return Target(URL, Trust("pin", pin=fake.certificate.spki_sha256), key or fake.api_key)


def _closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def scenario(code, fake, seam):
    """Arrange `fake` (seen at a.instance.test) so that reading its state fails with `code`; the target."""
    target = _pinned(fake)
    if code == "down":
        fake.respond(close=True)
    elif code == "timeout":
        fake.respond(delay=3)
    elif code == "connect":
        seam.add("b.instance.test", _closed_port())
        target = Target("https://b.instance.test", target.trust, fake.api_key)
    elif code == "tlsUntrusted":
        target = Target(URL, Trust("system"), fake.api_key)
    elif code == "tlsMismatch":
        target = Target(URL, Trust("pin", pin=make_certificate().spki_sha256), fake.api_key)
    elif code == "401":
        target = _pinned(fake, "ucm_ak_" + "x" * 43)
    elif code in ("403network", "403allowlist"):
        fake.respond(status=code)
    elif code == "503":
        fake.respond(status=503)
    elif code == "redirect":
        fake.respond(redirect="https://elsewhere.example.net/api/v2/system/instance")
    elif code == "keyNotFound":
        fake.row_missing = True
    elif code == "noRoute":
        fake.respond(status=404)
    elif code == "schema":
        fake.respond(drop=("cas",))
    elif code == "tooLarge":
        fake.respond(too_large=2 * 1024 * 1024)
    elif code == "invalid":
        fake.respond(body=b"<html>not json</html>", content_type="text/html")
    elif code == "forbiddenAddress":
        seam.add("c.instance.test", fake, address="127.0.0.1")
        target = Target("https://c.instance.test", target.trust, fake.api_key)
    else:
        raise AssertionError(code)
    return target


def attempt(client, code, target):
    """The call that fails with `code`: the key's own row for keyNotFound, the state route otherwise."""
    if code == "keyNotFound":
        return client.read_own_key(target, 7)
    return client.read_state(target)


def short_client(seam):
    return InstanceClient(seam.resolver, seam.connector, connect_timeout=1, read_timeout=1, total_timeout=2,
                          max_answer=64 * 1024)


@pytest.mark.parametrize("code", CODES)
def test_each_failure_has_its_type(code, fake_instance, loopback_seam):
    target = scenario(code, fake_instance, loopback_seam)
    with pytest.raises(InstanceError) as err:
        attempt(short_client(loopback_seam), code, target)
    assert err.value.code == code, err.value


def test_sixteen_diagnostics():
    assert len(set(CODES)) == 16


def test_503_carries_the_reason(fake_instance, seam_client):
    fake_instance.respond(status=503)
    with pytest.raises(InstanceError) as err:
        seam_client.read_state(_pinned(fake_instance))
    assert err.value.params["reason"].startswith("UCM is in safe mode")


def test_unknown_schema_version_is_named(fake_instance, seam_client):
    fake_instance.respond(set={"schema_version": 2})
    with pytest.raises(InstanceError) as err:
        seam_client.read_state(_pinned(fake_instance))
    assert err.value.code == "schema" and err.value.params["schema"] == "2"


def test_redirect_is_not_followed(loopback_seam, seam_client):
    with FakeInstance() as first, FakeInstance(("b.instance.test",)) as second:
        loopback_seam.add("a.instance.test", first)
        loopback_seam.add("b.instance.test", second)
        for location in ("https://b.instance.test/api/v2/system/instance", "/api/v2/system/instance"):
            first.respond(redirect=location)
            with pytest.raises(InstanceError) as err:
                seam_client.read_state(_pinned(first))
            assert err.value.code == "redirect"
            assert err.value.params["location"] == location
        assert len(first.requests()) == 2
        assert second.settled_connections() == []
        assert loopback_seam.resolved == ["a.instance.test", "a.instance.test"]


@pytest.mark.parametrize("announced", [True, False])
def test_oversized_answer_is_cut(announced, fake_instance, loopback_seam):
    client = short_client(loopback_seam)
    if announced:
        fake_instance.respond(body=b'{"data": "' + b"x" * (65 * 1024) + b'"}')
    else:
        fake_instance.respond(too_large=50 * 1024 * 1024)
    started = time.monotonic()
    with pytest.raises(InstanceError) as err:
        client.read_state(_pinned(fake_instance))
    assert err.value.code == "tooLarge" and err.value.params["size"] == 64 * 1024
    assert time.monotonic() - started < 2


def test_answer_at_the_limit_passes(fake_instance, loopback_seam):
    reply = short_client(loopback_seam).read_state(_pinned(fake_instance))
    size = len(repr(reply.data))
    big = InstanceClient(loopback_seam.resolver, loopback_seam.connector, max_answer=size * 4)
    assert big.read_state(_pinned(fake_instance)).data["version"]


def test_slow_answer_times_out(fake_instance, loopback_seam):
    # a byte every 0.1 s keeps each read under its 1 s limit: only the total limit (2 s) ends it
    fake_instance.respond(trickle=0.1)
    started = time.monotonic()
    with pytest.raises(InstanceError) as err:
        short_client(loopback_seam).read_state(_pinned(fake_instance))
    assert err.value.code == "timeout"
    assert time.monotonic() - started < 3.5


def test_deeply_nested_answer_is_invalid(fake_instance, seam_client):
    fake_instance.respond(body=b'{"data": ' + b"[" * 5000 + b"]" * 5000 + b"}")
    with pytest.raises(InstanceError) as err:
        seam_client.read_state(_pinned(fake_instance))
    assert err.value.code == "invalid"


def test_list_forbidden_is_not_a_failure(fake_instance, seam_client):
    listing = seam_client.list_keys_legacy(_pinned(fake_instance))
    assert listing.forbidden is True and listing.rows is None
