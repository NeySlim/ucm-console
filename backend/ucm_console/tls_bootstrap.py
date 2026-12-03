"""HTTPS certificate of the console: a provided pair is used as is, else a self-signed pair made once."""
import datetime
import ipaddress
import logging
import os
import socket

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CERT_NAME = "https_cert.pem"
KEY_NAME = "https_key.pem"
VALIDITY_DAYS = 3650

log = logging.getLogger(__name__)


class TlsError(RuntimeError):
    pass


def _fingerprint(cert_path):
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    return cert.fingerprint(hashes.SHA256()).hex(":")


def _hostname():
    try:
        name = socket.gethostname()
    except OSError:
        name = ""
    return name if name and len(name) <= 63 else "ucm-console"


def _self_signed():
    key = ec.generate_private_key(ec.SECP256R1())
    host = _hostname()
    name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, host),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "UCM Console Self-Signed"),
    ])
    now = datetime.datetime.now(datetime.UTC)
    alt = [x509.DNSName(host), x509.DNSName("localhost"),
           x509.IPAddress(ipaddress.ip_address("127.0.0.1")), x509.IPAddress(ipaddress.ip_address("::1"))]
    if host == "localhost":
        alt = alt[1:]
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=VALIDITY_DAYS))
        .add_extension(x509.SubjectAlternativeName(alt), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return cert.public_bytes(serialization.Encoding.PEM), key_pem


def _write_new(path, data, mode):
    # O_EXCL: an existing file is never replaced
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        os.fchmod(fd, mode)
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def ensure_certificate(config):
    """Return (certificate path, key path) for HTTPS; create a self-signed pair only when none exists."""
    if config.tls_cert or config.tls_key:
        if not (config.tls_cert and config.tls_key):
            raise TlsError("CONSOLE_TLS_CERT and CONSOLE_TLS_KEY go together")
        for path in (config.tls_cert, config.tls_key):
            if not path.is_file():
                raise TlsError(f"HTTPS file not found: {path}")
        log.info("HTTPS: provided certificate %s (SHA-256 %s)", config.tls_cert, _fingerprint(config.tls_cert))
        return config.tls_cert, config.tls_key

    cert_path, key_path = config.data_dir / CERT_NAME, config.data_dir / KEY_NAME
    if cert_path.exists() and key_path.exists():
        log.info("HTTPS: certificate %s (SHA-256 %s)", cert_path, _fingerprint(cert_path))
        return cert_path, key_path
    if cert_path.exists() or key_path.exists():
        raise TlsError(
            f"only one of {CERT_NAME} and {KEY_NAME} exists in {config.data_dir}: "
            "restore the missing file or remove both to get a new self-signed pair"
        )
    config.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    cert_pem, key_pem = _self_signed()
    _write_new(key_path, key_pem, 0o600)
    _write_new(cert_path, cert_pem, 0o644)
    log.info("HTTPS: created a self-signed certificate %s (SHA-256 %s)", cert_path, _fingerprint(cert_path))
    return cert_path, key_path
