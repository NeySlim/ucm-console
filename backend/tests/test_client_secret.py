"""The API key never shows in an exception, a repr, a traceback or a log line."""
import logging
import traceback

import pytest

from tests.test_client_errors import scenario, short_client
from ucm_console.instance_client import CODES, InstanceError, Target, Trust

# fake_instance, loopback_seam, seam_client
pytest_plugins = ("tests.support.loopback",)


def _texts(err):
    yield str(err)
    yield repr(err)
    yield err.detail
    yield repr(err.params)
    yield "".join(traceback.format_exception(err))


def test_key_never_in_exception_or_logs(fake_instance, loopback_seam, caplog):
    caplog.set_level(logging.DEBUG)
    key = fake_instance.api_key
    seen = []
    for code in CODES:
        fake_instance.respond()
        target = scenario(code, fake_instance, loopback_seam)
        if code == "401":
            # the refused key is a key too
            key = target.api_key
        assert target.api_key in (fake_instance.api_key, key)
        with pytest.raises(InstanceError) as err:
            short_client(loopback_seam).read_state(target)
        seen.append(err.value.code)
        for text in _texts(err.value):
            assert fake_instance.api_key not in text and target.api_key not in text, code
        assert target.api_key not in repr(target)
    assert seen == list(CODES)
    logged = caplog.text + "".join(repr(r.args) for r in caplog.records)
    assert caplog.records, "failures are logged"
    assert fake_instance.api_key not in logged and key not in logged


def test_key_travels_in_the_header_only(fake_instance, seam_client):
    target = Target("https://a.instance.test", Trust("pin", pin=fake_instance.certificate.spki_sha256),
                    fake_instance.api_key)
    seam_client.read_state(target)
    seam_client.verify_key(target)
    for method, path, headers in fake_instance.requests():
        assert fake_instance.api_key not in path
        assert headers["authorization"] == f"Bearer {fake_instance.api_key}"
        assert [v for v in headers.values() if fake_instance.api_key in v] == [headers["authorization"]]


@pytest.mark.parametrize("bad", ["ucm_ak_a\r\nX-Evil: 1", "ucm_ak_ a", "", "ucm_ak_é"])
def test_key_that_cannot_be_a_header_is_refused_unsent(bad, fake_instance, seam_client):
    target = Target("https://a.instance.test", Trust("pin", pin=fake_instance.certificate.spki_sha256), bad)
    with pytest.raises(InstanceError) as err:
        seam_client.read_state(target)
    assert err.value.code == "invalid"
    if bad:
        assert bad not in str(err.value) and bad not in repr(err.value)
    assert fake_instance.settled_connections() == []
