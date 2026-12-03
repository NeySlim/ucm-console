"""The only code of the console that talks to an instance.

One name resolution per call, the address guard on what it returned, the connection to that address,
the trust check before any byte of request; no redirect, no proxy, no URL taken from an answer.
"""
import contextlib
import dataclasses
import http.client
import io
import json
import logging
import socket
import ssl
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ..safe_text import clean
from . import errors, guard, schema, tls
from .errors import InstanceError
from .tls import PeerCertificate, Trust  # noqa: F401  (part of the client's interface)

log = logging.getLogger(__name__)

STATE_PATH = "/api/v2/system/instance"
VERIFY_PATH = "/api/v2/auth/verify"
KEYS_PATH = "/api/v2/account/apikeys"
RECENT = "recent"   # verify holds the `api_key` block: UCM of the 3.5 series and later
LEGACY = "legacy"   # 3.1 to 3.4
MAX_ANSWER = 1024 * 1024
MAX_DEPTH = 32
MAX_ITEMS = 1000
# UCM's refusals (auth/api_key_networks.py, utils/admin_allowlist.py): the two 403 an operator must tell apart
_KEY_NETWORK_REFUSAL = "This API key is not allowed from this address"
_ALLOWLIST_REFUSAL = "Access to the administration interface is not allowed from this address"
_KEY_NOT_FOUND = "API key not found"   # api/v2/account/apikeys.py, 404 on a key row
# what stands for the key when an instance or a proxy echoes the Authorization header back
KEY_MARK = "[api key]"
_PATH_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~/%")


@dataclass(frozen=True)
class Target:
    """An enrolled instance: where it is, how it is trusted, and the key, which no repr shows."""
    url: str
    trust: Trust
    api_key: str = field(repr=False)


@dataclass(frozen=True)
class Reply:
    data: object
    certificate: PeerCertificate

    @property
    def certificate_expires_at(self):
        return self.certificate.not_after


@dataclass(frozen=True)
class KeyInfo:
    generation: str
    scopes: tuple
    key_id: int | None
    key_name: str | None
    expires_at: str | None
    certificate: PeerCertificate
    # permissions held on some CAs only (ca_scopes, UCM 3.5 and later): never in `scopes`
    ca_scoped: tuple = ()


@dataclass(frozen=True)
class KeyList:
    rows: tuple | None
    # 403 on the list: not a failure (3.5 closes it to a key without read:apikeys)
    forbidden: bool
    certificate: PeerCertificate


@dataclass(frozen=True)
class KeyReading:
    generation: str
    scopes: tuple
    key_id: int | None
    found: bool
    expires_at: str | None
    key_prefix: str | None
    allowed_networks: tuple | None
    list_forbidden: bool
    certificate: PeerCertificate
    ca_scoped: tuple = ()
    row_scopes: tuple = ()   # the permissions stored on the key's row, () when it was not found


@dataclass(frozen=True)
class _Endpoint:
    url: str
    host: str
    port: int
    base: str
    host_header: str


def parse_url(url):
    """https://host[:port][/path], nothing else; InstanceError(invalid) otherwise."""
    bad = InstanceError(errors.INVALID, "the address must be https://host[:port][/path]", url=url)
    if not isinstance(url, str) or any(ord(c) < 0x21 or ord(c) == 0x7F for c in url):
        raise bad
    try:
        parts = urlsplit(url)
        port = parts.port or 443
    except ValueError:
        raise bad from None
    if parts.scheme.lower() != "https":
        raise InstanceError(errors.INVALID, "only https addresses are accepted", url=url)
    host = (parts.hostname or "").rstrip(".")
    # an international name is given in its ASCII (punycode) form
    if not host or not host.isascii() or parts.username is not None or parts.password is not None \
            or parts.query or parts.fragment:
        raise bad
    base = parts.path.rstrip("/")
    if any(c not in _PATH_CHARS for c in base):
        raise bad
    shown = f"[{host}]" if ":" in host else host
    host_header = shown if port == 443 else f"{shown}:{port}"
    return _Endpoint(url, host, port, base, host_header)


def system_resolver(host, port):
    """Every address the system resolver gives for host, in its order."""
    found = []
    for *_, sockaddr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        if sockaddr[0] not in found:
            found.append(sockaddr[0])
    return found


class _DeadlineIO(io.RawIOBase):
    """Reads under the read timeout and the call's total deadline: a slow trickle still ends."""

    def __init__(self, sock, read_timeout, deadline):
        self._sock, self._read, self._deadline = sock, read_timeout, deadline

    def readable(self):
        return True

    def readinto(self, buffer):
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("total time exceeded")
        self._sock.settimeout(min(self._read, remaining))
        return self._sock.recv_into(buffer)


class _Reader:
    def __init__(self, raw):
        self._raw = raw

    def makefile(self, mode, *args, **kwargs):
        return io.BufferedReader(self._raw)


def _bounded(value, depth=0):
    if depth > MAX_DEPTH:
        return False
    if isinstance(value, dict):
        return len(value) <= MAX_ITEMS and all(_bounded(v, depth + 1) for v in value.values())
    if isinstance(value, list):
        return len(value) <= MAX_ITEMS and all(_bounded(v, depth + 1) for v in value)
    return True


def _masked(text, key):
    """`text` with the key replaced, before any cut: a cut could leave a piece of it."""
    return text.replace(key, KEY_MARK) if key else text


def _message(body, key):
    """The `message` of an error body, the key masked, bounded; or the start of the text."""
    try:
        data = json.loads(body.decode("utf-8"))
        if isinstance(data, dict) and isinstance(data.get("message"), str):
            return clean(_masked(data["message"], key), 200)
    except (ValueError, RecursionError):
        pass
    return clean(_masked(body.decode("utf-8", errors="backslashreplace"), key), 200)


class InstanceClient:
    """`resolver(host, port) -> [address]` and `connector((address, port), timeout) -> socket` default to the
    system's; only tests replace them (tests/support/loopback.py), through the constructor or app.extensions."""

    def __init__(self, resolver=None, connector=None, is_own_address=guard.is_own_address, *,
                 connect_timeout=5.0, read_timeout=10.0, total_timeout=20.0, max_answer=MAX_ANSWER):
        self._resolver = resolver or system_resolver
        self._connector = connector or socket.create_connection
        self._is_own = is_own_address
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.total_timeout = total_timeout
        self.max_answer = max_answer

    # -- what other packages call

    def probe(self, url):
        """The certificate the instance presents, and whether the system CAs accept it; nothing is sent."""
        ep = parse_url(url)
        deadline = time.monotonic() + self.total_timeout
        addresses = self._resolve(ep)
        trusted, reason = True, None
        try:
            sock = self._open(ep, addresses, tls.system_context(), deadline)
        except InstanceError as exc:
            if exc.code != errors.TLS_UNTRUSTED:
                raise
            trusted, reason = False, exc.detail
            sock = self._open(ep, addresses, tls.unverified_context(), deadline)
        try:
            cert = tls.describe(sock.getpeercert(binary_form=True))
        finally:
            sock.close()
        return dataclasses.replace(cert, trusted_by_system=trusted, untrusted_reason=reason)

    def read_state(self, target):
        reply = self._call(target, "GET", STATE_PATH)
        state = reply.data
        if isinstance(state, dict) and state.get("schema_version") != schema.SCHEMA_VERSION:
            raise InstanceError(errors.SCHEMA, "unknown state schema", certificate=reply.certificate,
                                schema=clean(_masked(str(state.get("schema_version")), target.api_key), 20))
        self._conform(schema.STATE, state, reply.certificate)
        return reply

    def verify_key(self, target):
        """What the key is and holds; the generation is read from the answer, never from a version number."""
        reply = self._call(target, "GET", VERIFY_PATH)
        data = reply.data
        if not isinstance(data, dict) or data.get("authenticated") is not True:
            raise InstanceError(errors.UNAUTHORIZED, "the instance does not take the key",
                                certificate=reply.certificate)
        recent = "api_key" in data
        self._conform(schema.VERIFY_RECENT if recent else schema.VERIFY_LEGACY, data, reply.certificate)
        block = data["api_key"] if recent else {}
        limited = data.get("ca_scopes") if recent else None
        return KeyInfo(
            generation=RECENT if recent else LEGACY,
            scopes=tuple(data["permissions"]),
            key_id=block["id"] if isinstance(block.get("id"), int) and not isinstance(block["id"], bool) else None,
            key_name=block.get("name"),
            expires_at=block.get("expires_at"),
            certificate=reply.certificate,
            ca_scoped=tuple(p for p in limited if isinstance(p, str)) if isinstance(limited, dict) else (),
        )

    def read_own_key(self, target, key_id):
        reply = self._call(target, "GET", f"{KEYS_PATH}/{self._key_id(key_id)}")
        self._conform(schema.KEY_ROW, reply.data, reply.certificate)
        return reply

    def list_keys_legacy(self, target):
        """The keys of the account, on 3.1 to 3.4 only; a 403 is an answer, not a failure."""
        try:
            reply = self._call(target, "GET", KEYS_PATH)
        except InstanceError as exc:
            if exc.code == errors.INVALID and exc.params.get("status") == 403:
                return KeyList(rows=None, forbidden=True, certificate=exc.certificate)
            raise
        if not isinstance(reply.data, list):
            raise InstanceError(errors.SCHEMA, "the key list is not a list", certificate=reply.certificate)
        for row in reply.data:
            self._conform(schema.KEY_ROW, row, reply.certificate)
        return KeyList(rows=tuple(reply.data), forbidden=False, certificate=reply.certificate)

    def revoke_own_key(self, target, key_id):
        return self._call(target, "DELETE", f"{KEYS_PATH}/{self._key_id(key_id)}", want_data=False)

    def read_key(self, target):
        """verify, then the key's own row (recent) or the list searched by the key's prefix (legacy)."""
        info = self.verify_key(target)
        row, forbidden = None, False
        if info.generation == RECENT:
            if info.key_id is not None:
                try:
                    row = self.read_own_key(target, info.key_id).data
                except InstanceError as exc:
                    if exc.code != errors.KEY_NOT_FOUND:
                        raise
        else:
            listing = self.list_keys_legacy(target)
            forbidden = listing.forbidden
            matches = [r for r in listing.rows or () if r.get("key_prefix")
                       and target.api_key.startswith(r["key_prefix"])]
            row = matches[0] if len(matches) == 1 else None
        return KeyReading(
            generation=info.generation,
            scopes=info.scopes,
            key_id=row["id"] if row else info.key_id,
            found=row is not None,
            expires_at=row["expires_at"] if row else info.expires_at,
            key_prefix=row["key_prefix"] if row else None,
            allowed_networks=tuple(row["allowed_networks"]) if row else None,
            list_forbidden=forbidden,
            certificate=info.certificate,
            ca_scoped=info.ca_scoped,
            row_scopes=tuple(p for p in row.get("permissions") or () if isinstance(p, str)) if row else (),
        )

    # -- the connection

    @staticmethod
    def _key_id(key_id):
        if isinstance(key_id, bool) or not isinstance(key_id, int) or key_id < 0:
            raise ValueError("a key id is a non-negative integer")
        return key_id

    def _resolve(self, ep):
        try:
            addresses = self._resolver(ep.host, ep.port)
        except OSError as exc:
            raise InstanceError(errors.CONNECT, f"the name does not resolve: {type(exc).__name__}",
                                url=ep.url, reason="name resolution") from None
        return guard.check(list(addresses), self._is_own)

    def _open(self, ep, addresses, context, deadline):
        last = None
        for address in addresses:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                raw = self._connector((address, ep.port), min(self.connect_timeout, remaining))
            except TimeoutError:
                last = InstanceError(errors.TIMEOUT, "no connection in time", seconds=self.connect_timeout)
                continue
            except OSError as exc:
                last = InstanceError(errors.CONNECT, clean(exc.strerror or type(exc).__name__, 120),
                                     url=ep.url, reason=exc.strerror or type(exc).__name__)
                continue
            try:
                raw.settimeout(min(self.read_timeout, max(0.001, deadline - time.monotonic())))
                return context.wrap_socket(raw, server_hostname=ep.host)
            except ssl.SSLCertVerificationError as exc:
                raw.close()
                raise InstanceError(errors.TLS_UNTRUSTED, exc.verify_message or "certificate refused",
                                    reason=exc.verify_message) from None
            except TimeoutError:
                raw.close()
                raise InstanceError(errors.TIMEOUT, "no TLS handshake in time", seconds=self.read_timeout) from None
            except (ssl.SSLError, OSError) as exc:
                raw.close()
                raise InstanceError(errors.CONNECT, f"TLS handshake failed: {type(exc).__name__}",
                                    url=ep.url, reason="TLS handshake failed") from None
        raise last or InstanceError(errors.TIMEOUT, "no time left", seconds=self.total_timeout)

    def _call(self, target, method, path, want_data=True):
        try:
            return self._exchange(target, method, path, want_data)
        except InstanceError as exc:
            log.info("instance %s: %s %s: %s", clean(target.url, 200), method, path, exc)
            raise

    def _exchange(self, target, method, path, want_data):
        ep = parse_url(target.url)
        key = target.api_key
        # printable ASCII, no space: the key can neither break the header nor be echoed by a refusal
        if not isinstance(key, str) or not key or any(not (0x21 <= ord(c) <= 0x7E) for c in key):
            raise InstanceError(errors.INVALID, "the API key holds characters a header cannot carry")
        deadline = time.monotonic() + self.total_timeout
        addresses = self._resolve(ep)
        sock = self._open(ep, addresses, tls.context_for(target.trust), deadline)
        try:
            cert = tls.describe(sock.getpeercert(binary_form=True))
            if target.trust.mode == tls.PINNED and not tls.pin_matches(cert, target.trust.pin):
                raise InstanceError(errors.TLS_MISMATCH, "the instance presents another public key",
                                    certificate=cert)
            request = (f"{method} {ep.base}{path} HTTP/1.1\r\nHost: {ep.host_header}\r\n"
                       f"Authorization: Bearer {key}\r\nAccept: application/json\r\n"
                       "User-Agent: ucm-console\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            try:
                sock.sendall(request.encode("ascii"))
            except TimeoutError:
                raise InstanceError(errors.TIMEOUT, "the request could not be sent in time",
                                    certificate=cert, seconds=self.read_timeout) from None
            except OSError:
                raise InstanceError(errors.DOWN, "the connection closed before the request was sent",
                                    certificate=cert, reason="connection closed") from None
            status, headers, body = self._receive(sock, method, deadline, cert)
        finally:
            sock.close()
        return self._judge(path, status, headers, body, cert, want_data, key)

    def _receive(self, sock, method, deadline, cert):
        response = http.client.HTTPResponse(_Reader(_DeadlineIO(sock, self.read_timeout, deadline)), method=method)
        try:
            return self._read_response(response, cert)
        finally:
            with contextlib.suppress(Exception):
                response.close()

    def _read_response(self, response, cert):
        try:
            response.begin()
            length = response.getheader("Content-Length")
            if length and length.strip().isdigit() and int(length) > self.max_answer:
                raise InstanceError(errors.TOO_LARGE, "the answer announces more than the limit",
                                    certificate=cert, size=self.max_answer)
            chunks, total = [], 0
            while True:
                chunk = response.read(min(65536, self.max_answer + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > self.max_answer:
                    raise InstanceError(errors.TOO_LARGE, "the answer is larger than the limit",
                                        certificate=cert, size=self.max_answer)
                chunks.append(chunk)
            return response.status, response.headers, b"".join(chunks)
        except TimeoutError:
            raise InstanceError(errors.TIMEOUT, "no complete answer in time", certificate=cert,
                                seconds=self.total_timeout) from None
        except (http.client.RemoteDisconnected, ConnectionError, ssl.SSLError, http.client.IncompleteRead):
            raise InstanceError(errors.DOWN, "the connection closed without a complete answer",
                                certificate=cert, reason="connection closed") from None
        except (http.client.HTTPException, OSError, ValueError):
            raise InstanceError(errors.INVALID, "the answer is not HTTP", certificate=cert) from None

    def _judge(self, path, status, headers, body, cert, want_data, key):
        if 300 <= status < 400:
            raise InstanceError(errors.REDIRECT, f"HTTP {status}", certificate=cert, status=status,
                                location=clean(_masked(headers.get("Location", ""), key), 200))
        if status == 401:
            raise InstanceError(errors.UNAUTHORIZED, "the key was refused", certificate=cert, status=status)
        if status == 403:
            text = body[:4096].decode("utf-8", errors="replace")
            if _KEY_NETWORK_REFUSAL in text:
                raise InstanceError(errors.FORBIDDEN_NETWORK, "the key is refused from this address",
                                    certificate=cert, status=status)
            if _ALLOWLIST_REFUSAL in text:
                raise InstanceError(errors.FORBIDDEN_ALLOWLIST, "the administration access list refuses "
                                    "this address", certificate=cert, status=status)
            raise InstanceError(errors.INVALID, f"HTTP 403: {_message(body, key)}", certificate=cert,
                                status=status)
        if status == 404:
            # only an absent state route tells a UCM older than 3.1; a missing row is a key diagnostic
            if path == STATE_PATH:
                raise InstanceError(errors.NO_ROUTE, "the instance has no state route", certificate=cert,
                                    status=status)
            message = _message(body, key)
            if path.startswith(KEYS_PATH + "/") and message == _KEY_NOT_FOUND:
                raise InstanceError(errors.KEY_NOT_FOUND, "the instance does not hold this key",
                                    certificate=cert, status=status)
            raise InstanceError(errors.INVALID, f"HTTP 404: {message}", certificate=cert, status=status)
        if status == 503:
            reason = _message(body, key)
            raise InstanceError(errors.SAFE_MODE, reason, certificate=cert, status=status, reason=reason)
        if status >= 500:
            raise InstanceError(errors.DOWN, f"HTTP {status}", certificate=cert, status=status,
                                reason=f"HTTP {status}")
        if not 200 <= status < 300:
            raise InstanceError(errors.INVALID, f"HTTP {status}", certificate=cert, status=status)
        if not want_data and not body.strip():
            return Reply(None, cert)
        media = (headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if media != "application/json":
            raise InstanceError(errors.INVALID, "the answer is not JSON", certificate=cert)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError):
            raise InstanceError(errors.INVALID, "the answer is not JSON", certificate=cert) from None
        if not isinstance(payload, dict) or not _bounded(payload):
            raise InstanceError(errors.INVALID, "the answer is not a bounded JSON object", certificate=cert)
        if want_data and "data" not in payload:
            raise InstanceError(errors.INVALID, "the answer holds no data", certificate=cert)
        return Reply(payload.get("data"), cert)

    @staticmethod
    def _conform(shape, data, cert):
        problems = shape.errors(data)
        if problems:
            raise InstanceError(errors.SCHEMA, "; ".join(problems[:5]), certificate=cert)

