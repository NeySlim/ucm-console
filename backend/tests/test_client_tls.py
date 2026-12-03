"""Trust modes of the instance client: checked before any byte of request leaves the console."""
import pytest

from tests.support.fake_instance import FakeInstance, make_ca, make_certificate
from ucm_console.instance_client import InstanceError, Target, Trust

# fake_instance, loopback_seam, seam_client
pytest_plugins = ("tests.support.loopback",)

URL = "https://a.instance.test"


def pinned(fake, pin=None):
    return Target(URL, Trust("pin", pin=pin or fake.certificate.spki_sha256), fake.api_key)


def test_pinned_key_accepts_the_enrolled_certificate(fake_instance, seam_client):
    reply = seam_client.read_state(pinned(fake_instance))
    assert reply.data["schema_version"] == 1
    assert reply.certificate.spki_sha256 == fake_instance.certificate.spki_sha256


def test_pinned_key_survives_a_renewal_with_the_same_key(fake_instance, seam_client):
    target = pinned(fake_instance)
    first = fake_instance.certificate
    renewed = make_certificate(("a.instance.test",), key=first.key, days=400)
    fake_instance.set_certificate(renewed)
    reply = seam_client.read_state(target)
    assert reply.certificate.sha256 == renewed.sha256 != first.sha256
    assert reply.certificate_expires_at == renewed.not_after


def test_other_certificate_gets_no_request_byte(fake_instance, seam_client):
    target = pinned(fake_instance)
    fake_instance.set_certificate(make_certificate(("a.instance.test",)))
    with pytest.raises(InstanceError) as err:
        seam_client.read_state(target)
    assert err.value.code == "tlsMismatch"
    assert fake_instance.bytes_received() == 0
    assert fake_instance.connections and all(c.handshake for c in fake_instance.connections)
    assert fake_instance.requests() == []


def test_provided_ca_mode(loopback_seam, seam_client):
    ca, other = make_ca(), make_ca("Another CA")
    with FakeInstance(certificate=make_certificate(("a.instance.test",), issuer=ca)) as fake:
        loopback_seam.add("a.instance.test", fake)
        reply = seam_client.read_state(Target(URL, Trust("ca", ca_pem=ca.cert_pem.decode()), fake.api_key))
        assert reply.data["version"]
        with pytest.raises(InstanceError) as err:
            seam_client.read_state(Target(URL, Trust("ca", ca_pem=other.cert_pem.decode()), fake.api_key))
        assert err.value.code == "tlsUntrusted"
        assert len(fake.requests()) == 1


def test_provided_ca_mode_checks_the_name(loopback_seam, seam_client):
    ca = make_ca()
    with FakeInstance(certificate=make_certificate(("b.instance.test",), issuer=ca)) as fake:
        loopback_seam.add("a.instance.test", fake)
        with pytest.raises(InstanceError) as err:
            seam_client.read_state(Target(URL, Trust("ca", ca_pem=ca.cert_pem.decode()), fake.api_key))
        assert err.value.code == "tlsUntrusted"
        assert fake.bytes_received() == 0


def test_system_mode_refuses_self_signed(fake_instance, seam_client):
    with pytest.raises(InstanceError) as err:
        seam_client.read_state(Target(URL, Trust("system"), fake_instance.api_key))
    assert err.value.code == "tlsUntrusted"
    assert fake_instance.bytes_received() == 0


def test_presented_certificate_expiry_is_returned_in_each_mode(loopback_seam, seam_client):
    ca = make_ca()
    cert = make_certificate(("a.instance.test",), issuer=ca, days=123)
    with FakeInstance(certificate=cert) as fake:
        loopback_seam.add("a.instance.test", fake)
        probe = seam_client.probe(URL)
        assert probe.not_after == cert.not_after
        assert probe.trusted_by_system is False and probe.untrusted_reason
        assert probe.spki_sha256 == cert.spki_sha256 and probe.sha256 == cert.sha256
        assert "a.instance.test" in probe.subject and "Fake instance test CA" in probe.issuer
        assert fake.bytes_received() == 0
        for trust in (Trust("pin", pin=cert.spki_sha256), Trust("ca", ca_pem=ca.cert_pem.decode())):
            calls = (
                lambda: seam_client.read_state(Target(URL, trust, fake.api_key)),
                lambda: seam_client.verify_key(Target(URL, trust, fake.api_key)),
                lambda: seam_client.read_own_key(Target(URL, trust, fake.api_key), fake.key_id),
                lambda: seam_client.revoke_own_key(Target(URL, trust, fake.api_key), fake.key_id),
            )
            for call in calls:
                assert call().certificate.not_after == cert.not_after
        # a refused call still reports the certificate it saw
        with pytest.raises(InstanceError) as err:
            seam_client.read_state(Target(URL, Trust("pin", pin=cert.spki_sha256), "ucm_ak_wrong"))
        assert err.value.code == "401" and err.value.certificate.not_after == cert.not_after


def test_pin_takes_colons_and_capitals(fake_instance, seam_client):
    pin = ":".join(fake_instance.certificate.spki_sha256[i:i + 2] for i in range(0, 64, 2)).upper()
    assert seam_client.read_state(pinned(fake_instance, pin)).data["version"]


def test_system_mode_accepts_what_the_system_trusts(loopback_seam, seam_client, tmp_path, monkeypatch):
    ca = make_ca()
    cert = make_certificate(("a.instance.test",), issuer=ca)
    store = tmp_path / "system-cas.pem"
    store.write_bytes(ca.cert_pem)
    # OpenSSL locates the system store through SSL_CERT_FILE: the test makes its CA a system CA
    monkeypatch.setenv("SSL_CERT_FILE", str(store))
    with FakeInstance(certificate=cert) as fake:
        loopback_seam.add("a.instance.test", fake)
        assert seam_client.probe(URL).trusted_by_system is True
        reply = seam_client.read_state(Target(URL, Trust("system"), fake.api_key))
        assert reply.certificate.not_after == cert.not_after
