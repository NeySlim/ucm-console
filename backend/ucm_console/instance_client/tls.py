"""Trust modes and the certificate an instance presents."""
import hashlib
import hmac
import ssl
from dataclasses import dataclass, field
from datetime import datetime

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from ..safe_text import clean

SYSTEM = "system"
PROVIDED_CA = "ca"
PINNED = "pin"
MODES = (SYSTEM, PROVIDED_CA, PINNED)


def normalize_pin(value):
    """A SHA-256 written in hex, with or without colons, as 64 lower-case hex digits; ValueError otherwise."""
    text = str(value or "").replace(":", "").strip().lower()
    if len(text) != 64 or any(c not in "0123456789abcdef" for c in text):
        raise ValueError("a pin is the SHA-256 of a public key, 64 hexadecimal digits")
    return text


@dataclass(frozen=True)
class Trust:
    """`system`: the system CAs; `ca`: only the CA given in PEM; `pin`: only the public key whose
    SubjectPublicKeyInfo has this SHA-256."""
    mode: str
    ca_pem: str | None = field(default=None, repr=False)
    pin: str | None = None

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"unknown trust mode {self.mode!r}")
        if self.mode == PROVIDED_CA and not self.ca_pem:
            raise ValueError("the provided CA mode needs a CA certificate")
        if self.mode == PINNED:
            object.__setattr__(self, "pin", normalize_pin(self.pin))


@dataclass(frozen=True)
class PeerCertificate:
    sha256: str
    spki_sha256: str
    subject: str
    issuer: str
    not_before: datetime
    not_after: datetime
    # set by probe only: whether the system CAs accept it for the name of the URL
    trusted_by_system: bool | None = None
    untrusted_reason: str | None = None


def _base_context():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def system_context():
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def unverified_context():
    """No chain check: for the pin, compared before any byte of request, and for probe, which sends none."""
    ctx = _base_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def context_for(trust):
    if trust.mode == SYSTEM:
        return system_context()
    if trust.mode == PROVIDED_CA:
        # only the given CA: create_default_context loads the system CAs only when given none
        ctx = ssl.create_default_context(cadata=trust.ca_pem)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        return ctx
    return unverified_context()


def describe(der):
    cert = x509.load_der_x509_certificate(der)
    spki = cert.public_key().public_bytes(serialization.Encoding.DER,
                                          serialization.PublicFormat.SubjectPublicKeyInfo)
    return PeerCertificate(
        sha256=cert.fingerprint(hashes.SHA256()).hex(),
        spki_sha256=hashlib.sha256(spki).hexdigest(),
        subject=clean(cert.subject.rfc4514_string(), 300),
        issuer=clean(cert.issuer.rfc4514_string(), 300),
        not_before=cert.not_valid_before_utc,
        not_after=cert.not_valid_after_utc,
    )


def pin_matches(certificate, pin):
    return hmac.compare_digest(certificate.spki_sha256, normalize_pin(pin))
