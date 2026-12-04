"""What enrolment checks before anything is stored: the address, the certificate the operator confirmed, the key."""
import json
from dataclasses import dataclass

from cryptography import x509
from flask import jsonify

from .. import crypto
from ..auth import clock
from ..instance_client import InstanceError, Target, Trust, client_for, errors
from ..instance_client.client import parse_url
from ..instance_client.tls import PINNED, PROVIDED_CA, SYSTEM, MODES, normalize_pin
from . import width

KEY_PREFIX_LENGTH = 12   # what UCM keeps of a key (auth/unified.py), and all the audit ever holds
MAX_KEY = 512
MAX_CA_PEM = 64 * 1024
MAX_NAME = 200
MAX_INSTANCE_ID = 64


class EnrollError(ValueError):
    def __init__(self, code, message, status=400, **extra):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra

    def response(self):
        return jsonify({"error": {"code": self.code, "message": self.message, **self.extra}}), self.status


def instance_error(exc):
    """A diagnostic of the instance client as an answer: its code, its bounded detail and parameters."""
    status = 400 if exc.code == "forbiddenAddress" else 502
    return EnrollError(exc.code, exc.detail or exc.code, status, params=dict(exc.params))


def canonical_url(value):
    """https://host[:port][/path], host in lower case, no default port, no trailing slash."""
    try:
        ep = parse_url(value)
    except InstanceError:
        raise EnrollError("invalid_url", "The address must be https://host[:port][/path].") from None
    return f"https://{ep.host_header}{ep.base}"


def name_of(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > MAX_NAME \
            or any(not c.isprintable() for c in value):
        raise EnrollError("invalid_instance", f"A name has 1 to {MAX_NAME} printable characters.")
    return value.strip()


def is_instance_id(value):
    """An instance_id an operator can read and type: what is learnt or accepted, nothing else."""
    return isinstance(value, str) and bool(value) and len(value) <= MAX_INSTANCE_ID and value.isprintable()


def api_key_of(value):
    # printable ASCII without space, as the client sends it; the value never reaches a message
    if not isinstance(value, str) or not value.startswith("ucm_ak_") or len(value) > MAX_KEY \
            or any(not (0x21 <= ord(c) <= 0x7E) for c in value):
        raise EnrollError("invalid_key", "This is not a UCM API key: it starts with ucm_ak_.")
    return value


def prefix_of(api_key):
    return api_key[:KEY_PREFIX_LENGTH]


def fingerprint_of(value):
    try:
        return normalize_pin(value)
    except ValueError:
        raise EnrollError("fingerprint_required", "Confirm the certificate fingerprint (SHA-256).") from None


@dataclass(frozen=True)
class TrustChoice:
    mode: str
    ca_pem: str | None


def trust_of(value):
    """{"mode": "pin" | "ca" | "system", "ca_pem": …}; the pin itself is taken from the confirmed certificate."""
    value = {"mode": PINNED} if value is None else value
    if not isinstance(value, dict) or value.get("mode") not in MODES or set(value) - {"mode", "ca_pem"}:
        raise EnrollError("invalid_trust", f"A trust mode is one of {', '.join(MODES)}.")
    ca_pem = value.get("ca_pem")
    if value["mode"] != PROVIDED_CA:
        if ca_pem:
            raise EnrollError("invalid_trust", "Only the provided CA mode takes a CA certificate.")
        return TrustChoice(value["mode"], None)
    if not isinstance(ca_pem, str) or len(ca_pem) > MAX_CA_PEM:
        raise EnrollError("invalid_trust", "Paste the CA certificate in PEM.")
    try:
        cert = x509.load_pem_x509_certificate(ca_pem.encode("ascii"))
        constraints = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
    except (ValueError, UnicodeEncodeError, x509.ExtensionNotFound):
        raise EnrollError("invalid_trust", "Paste the CA certificate in PEM.") from None
    if not constraints.ca:
        raise EnrollError("invalid_trust", "This certificate is not a CA.")
    return TrustChoice(PROVIDED_CA, ca_pem.strip() + "\n")


def certificate_view(cert):
    return {
        "fingerprint": cert.sha256, "public_key_sha256": cert.spki_sha256,
        "subject": cert.subject, "issuer": cert.issuer,
        "not_before": cert.not_before.isoformat(), "not_after": cert.not_after.isoformat(),
        "trusted_by_system": cert.trusted_by_system, "untrusted_reason": cert.untrusted_reason,
    }


def probe(url):
    """The certificate the instance presents now; nothing is sent, no key exists yet."""
    try:
        return client_for().probe(url)
    except InstanceError as exc:
        raise instance_error(exc) from None


def confirmed(url, fingerprint, choice):
    """The live certificate when it is the one the operator confirmed, and the Trust that follows from it."""
    cert = probe(url)
    if cert.sha256 != fingerprint:
        raise EnrollError("fingerprintMismatch", "The instance presents another certificate than the one "
                          "confirmed. Compare it again.", 409, certificate=certificate_view(cert))
    if choice.mode == SYSTEM and not cert.trusted_by_system:
        raise EnrollError("tlsUntrusted", "The system CAs do not trust this certificate: pin its key or "
                          "provide its CA.", 400)
    trust = Trust(choice.mode, ca_pem=choice.ca_pem, pin=cert.spki_sha256 if choice.mode == PINNED else None)
    return cert, trust


@dataclass(frozen=True)
class Reading:
    key: object        # KeyReading
    state: dict
    verdict: object    # width.Verdict
    id_ignored: bool = False   # an instance_id was declared but is_instance_id refused it


def read(url, trust, api_key):
    """State, then key, through the trust already confirmed: the key leaves only after that.

    The state route is protected, so its refusal names the cause (401, key network, no route on a 3.0, a 403
    for a scope missing, then named by reading the key); UCM's verify is public and answers any refused key
    with `authenticated: false`."""
    target = Target(url, trust, api_key)
    client = client_for()
    try:
        try:
            state = client.read_state(target).data
        except InstanceError as exc:
            _scope_refusal(client, target, exc)
            raise
        key = client.read_key(target)
        if not key.found:
            raise EnrollError("keyNotFound", "The key could not be found among its owner's keys.", 400)
    except InstanceError as exc:
        raise instance_error(exc) from None
    # an id that is_instance_id refuses is stored as unconfirmed (None), never as given
    reported = state.get("instance_id")
    state = {**state, "instance_id": reported if is_instance_id(reported) else None}
    ha = bool((state.get("mode") or {}).get("ha"))
    return Reading(key, state, width.judge(key, ha, clock.now()),
                   id_ignored=reported is not None and state["instance_id"] is None)


def _scope_refusal(client, target, exc):
    """A 403 of the state route names keyMissingScope when the key, read through verify, lacks a scope."""
    if exc.code != errors.INVALID or exc.params.get("status") != 403:
        return
    try:
        key = client.read_key(target)
    except InstanceError:
        return
    verdict = width.judge(key, False, clock.now())
    if verdict.missing:
        raise refusal_of(verdict) from None


def refusal_of(verdict):
    if verdict.missing:
        return EnrollError("keyMissingScope", f"The key lacks {', '.join(verdict.missing)}.", 400,
                           scopes=list(verdict.missing))
    return EnrollError("keyTooWide", f"The key holds scopes the console refuses: {', '.join(verdict.refused)}. "
                       "Create a key with read:instance alone, or with the Instance management (fleet console) preset "
                       "if the console starts backups and updates.", 400,
                       scopes=list(verdict.refused))


def key_columns(api_key, reading):
    key = reading.key
    return {
        "api_key_sealed": crypto.seal(api_key),
        "key_prefix": key.key_prefix or prefix_of(api_key),
        "key_id": key.key_id,
        "key_scopes": json.dumps(list(reading.verdict.held)),
        "key_networks": None if key.allowed_networks is None else json.dumps(list(key.allowed_networks)),
        "key_expires_at": key.expires_at,
        "generation": key.generation,
        "version": str(reading.state.get("version"))[:40] if reading.state.get("version") is not None else None,
        "ha": 1 if (reading.state.get("mode") or {}).get("ha") else 0,
    }


NO_KEY = {"api_key_sealed": None, "key_prefix": None, "key_id": None, "key_scopes": None, "key_networks": None,
          "key_expires_at": None}


def target_of(row):
    """The Target of a stored instance, or None without a key."""
    if not row["api_key_sealed"]:
        return None
    trust = Trust(row["trust_mode"], ca_pem=row["ca_pem"], pin=row["pin"])
    return Target(row["url"], trust, crypto.unseal(row["api_key_sealed"]))
