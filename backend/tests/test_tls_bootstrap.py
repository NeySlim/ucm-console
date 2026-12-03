import dataclasses
import logging
import stat

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from tests.support.fixtures import make_config
from ucm_console import tls_bootstrap


@pytest.fixture
def config(tmp_path):
    return make_config(tmp_path, f"sqlite:///{tmp_path}/unused.db")


def _fingerprint(path):
    return x509.load_pem_x509_certificate(path.read_bytes()).fingerprint(hashes.SHA256())


def _public(key):
    return key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def test_self_signed_certificate_is_created_at_first_start(config):
    assert not config.data_dir.exists()
    cert_path, key_path = tls_bootstrap.ensure_certificate(config)
    assert cert_path == config.data_dir / "https_cert.pem"
    assert key_path == config.data_dir / "https_key.pem"
    assert stat.S_IMODE(key_path.stat().st_mode) == 0o600
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    assert _public(cert.public_key()) == _public(key.public_key())
    assert cert.issuer == cert.subject
    names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "localhost" in names.get_values_for_type(x509.DNSName)


def test_second_start_keeps_the_same_certificate(config):
    cert_path, key_path = tls_bootstrap.ensure_certificate(config)
    first, first_key = _fingerprint(cert_path), key_path.read_bytes()
    again = tls_bootstrap.ensure_certificate(config)
    assert again == (cert_path, key_path)
    assert _fingerprint(cert_path) == first
    assert key_path.read_bytes() == first_key

    # one file without the other is never completed by a new pair
    cert_path.unlink()
    with pytest.raises(tls_bootstrap.TlsError):
        tls_bootstrap.ensure_certificate(config)
    assert key_path.read_bytes() == first_key


def test_provided_certificate_is_used_and_nothing_is_created(tmp_path, config):
    elsewhere = make_config(tmp_path / "elsewhere", "sqlite://")
    made_cert, made_key = tls_bootstrap.ensure_certificate(elsewhere)
    provided = dataclasses.replace(config, tls_cert=made_cert, tls_key=made_key)
    before = (made_cert.read_bytes(), made_key.read_bytes())

    assert tls_bootstrap.ensure_certificate(provided) == (made_cert, made_key)
    assert (made_cert.read_bytes(), made_key.read_bytes()) == before
    assert not (config.data_dir / "https_cert.pem").exists()
    assert not (config.data_dir / "https_key.pem").exists()

    # files placed in the data directory are used as they are
    config.data_dir.mkdir(parents=True)
    (config.data_dir / "https_cert.pem").write_bytes(before[0])
    (config.data_dir / "https_key.pem").write_bytes(before[1])
    tls_bootstrap.ensure_certificate(config)
    assert (config.data_dir / "https_cert.pem").read_bytes() == before[0]

    # a provided path that does not exist is an error, not a reason to create one
    with pytest.raises(tls_bootstrap.TlsError):
        tls_bootstrap.ensure_certificate(dataclasses.replace(config, tls_cert=tmp_path / "missing.pem"))


def test_private_key_never_in_logs(config, caplog):
    caplog.set_level(logging.DEBUG)
    _cert_path, key_path = tls_bootstrap.ensure_certificate(config)
    tls_bootstrap.ensure_certificate(config)
    pem = key_path.read_text()
    body = [line for line in pem.splitlines() if line and not line.startswith("-----")]
    assert body
    key = serialization.load_pem_private_key(pem.encode(), password=None)
    assert isinstance(key, ec.EllipticCurvePrivateKey)
    secret = format(key.private_numbers().private_value, "x")
    logged = caplog.text
    assert "https_cert.pem" in logged
    for line in body:
        assert line not in logged
    assert secret not in logged and str(key.private_numbers().private_value) not in logged
