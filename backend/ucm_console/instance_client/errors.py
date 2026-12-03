"""Typed failures of the instance client: one code per diagnostic the interface explains."""
from ..safe_text import clean

DOWN = "down"
TIMEOUT = "timeout"
CONNECT = "connect"
TLS_UNTRUSTED = "tlsUntrusted"
TLS_MISMATCH = "tlsMismatch"
UNAUTHORIZED = "401"
FORBIDDEN_NETWORK = "403network"
FORBIDDEN_ALLOWLIST = "403allowlist"
SAFE_MODE = "503"
REDIRECT = "redirect"
NO_ROUTE = "noRoute"
KEY_NOT_FOUND = "keyNotFound"
SCHEMA = "schema"
TOO_LARGE = "tooLarge"
INVALID = "invalid"
FORBIDDEN_ADDRESS = "forbiddenAddress"

CODES = (
    DOWN, TIMEOUT, CONNECT, TLS_UNTRUSTED, TLS_MISMATCH, UNAUTHORIZED, FORBIDDEN_NETWORK,
    FORBIDDEN_ALLOWLIST, SAFE_MODE, REDIRECT, NO_ROUTE, KEY_NOT_FOUND, SCHEMA, TOO_LARGE, INVALID, FORBIDDEN_ADDRESS,
)
_LIMIT = 300


class InstanceError(Exception):
    """`code` is one of CODES; `detail` and `params` are bounded text, never the API key nor a body."""

    def __init__(self, code, detail="", certificate=None, **params):
        if code not in CODES:
            raise ValueError(f"unknown instance error code {code!r}")
        self.code = code
        self.detail = clean(detail, _LIMIT) if detail else ""
        self.params = {k: v if v is None or isinstance(v, (int, float)) else clean(v, _LIMIT)
                       for k, v in params.items()}
        # the certificate the instance presented, when the handshake went that far
        self.certificate = certificate
        super().__init__(f"{code}: {self.detail}" if self.detail else code)

    def __repr__(self):
        return f"InstanceError({self.code!r}, {self.detail!r})"
