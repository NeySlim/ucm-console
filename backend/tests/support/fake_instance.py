"""A local HTTPS server that answers like a UCM instance, from the answers UCM recorded (contracts/).

It counts the bytes each connection sends after the TLS handshake, keeps every request it read, and can
answer slowly, by a redirect, too much, or with 401, 403, 404, 503. Reused by every lot that needs an
instance; reached through the loopback seam (tests/support/loopback.py), never through the address guard.
"""
import copy
import datetime
import hashlib
import json
import secrets
import socket
import ssl
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from ucm_console.instance_client import schema

DEFAULT_NAME = "a.instance.test"
KEY_NETWORK_REFUSAL = "This API key is not allowed from this address"
ALLOWLIST_REFUSAL = "Access to the administration interface is not allowed from this address"
SCOPE_REFUSAL = "Insufficient permissions"   # require_auth of UCM (auth/unified.py), a scope missing


def new_api_key():
    return "ucm_ak_" + secrets.token_urlsafe(32)


@dataclass
class Certificate:
    cert: x509.Certificate
    key: object

    @property
    def cert_pem(self):
        return self.cert.public_bytes(serialization.Encoding.PEM)

    @property
    def key_pem(self):
        return self.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption())

    @property
    def spki_sha256(self):
        spki = self.cert.public_key().public_bytes(serialization.Encoding.DER,
                                                   serialization.PublicFormat.SubjectPublicKeyInfo)
        return hashlib.sha256(spki).hexdigest()

    @property
    def sha256(self):
        return self.cert.fingerprint(hashes.SHA256()).hex()

    @property
    def not_after(self):
        return self.cert.not_valid_after_utc


def _ski(key):
    return x509.SubjectKeyIdentifier.from_public_key(key.public_key())


def make_ca(name="Fake instance test CA"):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                     crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(_ski(key), critical=False)
        .sign(key, hashes.SHA256())
    )
    return Certificate(cert, key)


def make_certificate(names=(DEFAULT_NAME,), *, key=None, issuer=None, days=90):
    """A server certificate for `names`; self-signed unless `issuer` (a Certificate of make_ca) is given.
    Passing the `key` of an earlier certificate makes a renewal that keeps the public key."""
    key = key or ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])])
    now = datetime.datetime.now(datetime.UTC)
    builder = (
        x509.CertificateBuilder().subject_name(subject)
        .issuer_name(issuer.cert.subject if issuer else subject).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(_ski(key), critical=False)
    )
    if issuer:
        builder = builder.add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer.key.public_key()), critical=False)
    return Certificate(builder.sign(issuer.key if issuer else key, hashes.SHA256()), key)


@dataclass
class Connection:
    handshake: bool = False
    bytes_after_handshake: int = 0
    request: tuple | None = None   # (method, path, headers)


def state_answer(case="system_instance", version=None):
    data = copy.deepcopy(schema.load(case)["response"])
    if version is not None:
        data["version"] = version
    return data


def verify_answer(generation="recent", permissions=("read:instance",), key_id=7, expires_at="2027-11-26T10:00:00Z",
                  ca_scopes=None):
    data = copy.deepcopy(schema.load("auth_verify_api_key")["response"])
    data["permissions"] = list(permissions)
    if generation == "recent":
        data["api_key"].update(id=key_id, expires_at=expires_at)
        data["ca_scopes"] = copy.deepcopy(ca_scopes or {})
        return data
    # 3.1 to 3.4: no api_key, no ca_scopes, a session-shaped answer
    for name in ("api_key", "ca_scopes"):
        data.pop(name)
    data["user"].pop("custom_role_name")
    data["user"]["email"] = "admin@example.org"
    data.update(csrf_token=None, force_password_change=False, timezone="UTC")
    return data


class FakeInstance:
    """`behaviour` keys (see respond): status, message, redirect, too_large, delay, trickle, close, body, drop,
    content_type, set (fields put in the state answer), state_refused (the state route answers 403 Insufficient permissions)."""

    def __init__(self, names=(DEFAULT_NAME,), *, case="system_instance", generation="recent", version=None,
                 api_key=None, certificate=None, key_id=7, permissions=("read:instance",)):
        self.names = tuple(names)
        self.case, self.generation, self.version = case, generation, version
        self.api_key = api_key or new_api_key()
        self.key_id = key_id
        self.permissions = tuple(permissions)
        self.ca_scopes = {}         # 3.5: {permission: [CA id, ...]}, held on those CAs only
        self.row_permissions = None  # what the key's row stores, when not `permissions`
        self.listed_prefix = None   # the prefix the legacy list shows for the key, when not its own
        self.row_missing = False    # verify takes the key, its own row answers 404 "API key not found"
        self.expires_at = "2027-11-26T10:00:00Z"   # the key's expiry, None for none
        self.allowed_networks = []  # the networks the key is bound to
        self.revoked = []
        self.connections = []
        self.behaviour = {}
        self._dir = tempfile.TemporaryDirectory(prefix="fake-instance-")
        self._lock = threading.Condition()
        self._active = 0
        self._sock = None
        self._stop = threading.Event()
        self.set_certificate(certificate or make_certificate(self.names))

    # -- control

    def set_certificate(self, certificate):
        cert_path, key_path = Path(self._dir.name) / "cert.pem", Path(self._dir.name) / "key.pem"
        cert_path.write_bytes(certificate.cert_pem)
        key_path.write_bytes(certificate.key_pem)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert_path, key_path)
        self.certificate, self._context = certificate, ctx

    def respond(self, **behaviour):
        self.behaviour = behaviour
        return self

    def start(self):
        self._sock = socket.create_server(("127.0.0.1", 0))
        self._sock.settimeout(0.2)
        threading.Thread(target=self._serve, daemon=True).start()
        return self

    def stop(self):
        self._stop.set()
        if self._sock:
            self._sock.close()
        self.wait_idle()
        self._dir.cleanup()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    @property
    def port(self):
        return self._sock.getsockname()[1]

    @property
    def key_prefix(self):
        return self.api_key[:12]

    def wait_idle(self, timeout=10):
        """Until every connection taken so far is finished: counters are then final."""
        end = time.monotonic() + timeout
        with self._lock:
            while self._active:
                left = end - time.monotonic()
                if left <= 0:
                    break
                self._lock.wait(left)

    def settled_connections(self, pause=0.5):
        """The connections once any pending one was accepted and finished: for asserting there were none."""
        time.sleep(pause)
        self.wait_idle()
        return list(self.connections)

    def bytes_received(self):
        self.wait_idle()
        return sum(c.bytes_after_handshake for c in self.connections)

    def requests(self):
        self.wait_idle()
        return [c.request for c in self.connections if c.request]

    # -- serving

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except (TimeoutError, OSError):
                continue
            record = Connection()
            with self._lock:
                self._active += 1
                self.connections.append(record)
            threading.Thread(target=self._handle, args=(conn, record), daemon=True).start()

    def _handle(self, conn, record):
        try:
            conn.settimeout(5)
            try:
                tls = self._context.wrap_socket(conn, server_side=True)
            except (ssl.SSLError, OSError):
                return
            record.handshake = True
            try:
                self._exchange(tls, record)
            except (ssl.SSLError, OSError):
                pass
            finally:
                tls.close()
        finally:
            conn.close()
            with self._lock:
                self._active -= 1
                self._lock.notify_all()

    def _read_request(self, tls, record):
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = tls.recv(65536)
            if not chunk:
                return None
            record.bytes_after_handshake += len(chunk)
            data += chunk
        head = data.split(b"\r\n\r\n", 1)[0].decode("latin-1")
        lines = head.split("\r\n")
        method, path, _ = lines[0].split(" ", 2)
        headers = {}
        for line in lines[1:]:
            name, _, value = line.partition(":")
            headers[name.strip().lower()] = value.strip()
        record.request = (method, path, headers)
        return method, path, headers

    def _exchange(self, tls, record):
        request = self._read_request(tls, record)
        if request is None:
            return
        b = self.behaviour
        if b.get("close"):
            return
        if b.get("delay"):
            time.sleep(b["delay"])
        status, headers, body = self._answer(*request)
        head = f"HTTP/1.1 {status} X\r\n" + "".join(f"{k}: {v}\r\n" for k, v in headers.items()) + "\r\n"
        if b.get("trickle"):
            for byte in head.encode():
                tls.sendall(bytes([byte]))
                time.sleep(b["trickle"])
        else:
            tls.sendall(head.encode())
        if b.get("too_large"):
            chunk = b"x" * 65536
            try:
                for _ in range(b["too_large"] // len(chunk) + 1):
                    tls.sendall(chunk)
            except OSError:
                pass
            return
        tls.sendall(body)

    def _authorized(self, headers):
        auth = headers.get("authorization", "")
        given = auth[7:] if auth.startswith("Bearer ") else headers.get("x-api-key", "")
        return secrets.compare_digest(given.encode(), self.api_key.encode())

    def _answer(self, method, path, headers):
        b = self.behaviour
        # "{authorization}" in a redirect or a message stands for the header received: an echoing proxy
        echo = headers.get("authorization", "")
        if b.get("redirect"):
            return 302, {"Location": b["redirect"].replace("{authorization}", echo), "Content-Length": "0"}, b""
        if b.get("too_large"):
            return 200, {"Content-Type": "application/json"}, b""
        if b.get("body") is not None:
            return 200, {"Content-Type": b.get("content_type", "application/json"),
                         "Content-Length": str(len(b["body"]))}, b["body"]
        status = b.get("status")
        # verify is public on UCM: a key it refuses, whatever the reason (unknown, revoked, expired, outside its
        # networks), gets 200 with `authenticated: false`, never the 401 or 403 the protected routes answer
        if method == "GET" and path == "/api/v2/auth/verify" and b.get("message") is None and (
                status in (401, "403network") or not self._authorized(headers)):
            return _ok({"authenticated": False})
        if b.get("message") is not None:
            return _problem(status, b["message"].replace("{authorization}", echo))
        if status == "403network":
            return _problem(403, KEY_NETWORK_REFUSAL)
        if status == "403allowlist":
            return _problem(403, ALLOWLIST_REFUSAL)
        if status == 503:
            return _problem(503, "UCM is in safe mode: encryption key missing.")
        if status == 404:
            return _problem(404, "Not found")
        if status == 401 or not self._authorized(headers):
            return _problem(401, "Authentication required")
        return self._route(method, path)

    def _route(self, method, path):
        b = self.behaviour
        if method == "GET" and path == "/api/v2/system/instance":
            # UCM's state route requires read:instance, or a wildcard that holds it
            if b.get("state_refused") or not {"read:instance", "read:*", "*"} & set(self.permissions):
                return _problem(403, SCOPE_REFUSAL)
            data = state_answer(self.case, self.version)
            for name in b.get("drop", ()):
                data.pop(name, None)
            data.update(b.get("set", {}))
            return _ok(data)
        if method == "GET" and path == "/api/v2/auth/verify":
            return _ok(verify_answer(self.generation, self.permissions, self.key_id, self.expires_at,
                                     self.ca_scopes))
        if path == "/api/v2/account/apikeys" and method == "GET":
            if self.generation == "recent":
                return _problem(403, "Missing permission: read:apikeys")
            return _ok([self._row(3, "ucm_ak_ZZZZ"), self._row(self.key_id, self.listed_prefix or self.key_prefix)])
        if path.startswith("/api/v2/account/apikeys/"):
            key_id = path.rsplit("/", 1)[1]
            if not key_id.isdigit() or int(key_id) != self.key_id or self.row_missing:
                return _problem(404, "API key not found")
            if method == "GET":
                return _ok(self._row(self.key_id, self.key_prefix))
            if method == "DELETE":
                self.revoked.append(self.key_id)
                body = json.dumps({"success": True, "message": "API key revoked"}).encode()
                return 200, {"Content-Type": "application/json", "Content-Length": str(len(body))}, body
        return _problem(404, "Not found")

    def _row(self, key_id, prefix):
        row = copy.deepcopy(schema.load("account_apikey")["response"])
        stored = self.permissions if self.row_permissions is None else self.row_permissions
        row.update(id=key_id, key_prefix=prefix, permissions=list(stored), expires_at=self.expires_at,
                   allowed_networks=list(self.allowed_networks))
        return row


def _ok(data):
    body = json.dumps({"success": True, "data": data}).encode()
    return 200, {"Content-Type": "application/json", "Content-Length": str(len(body))}, body


def _problem(status, message):
    body = json.dumps({"type": "about:blank", "status": status, "detail": message, "error": True,
                       "message": message, "code": status}).encode()
    return status, {"Content-Type": "application/problem+json", "Content-Length": str(len(body))}, body
