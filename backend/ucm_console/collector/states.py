"""The ten states of an instance, what an answer or a failure makes of it, and the state kept: the contract's fields only."""
import json
from dataclasses import dataclass

from ..instance_client import errors, schema
from ..inventory.enroll import is_instance_id
from ..safe_text import clean

PENDING = "pending"
UP = "up"
DEGRADED = "degraded"
MAINTENANCE = "maintenance"
SAFE_MODE = "safe_mode"
DOWN = "down"
AUTH_FAILED = "auth_failed"
TLS_MISMATCH = "tls_mismatch"
IDENTITY_CHANGED = "identity_changed"
UNSUPPORTED = "unsupported"
STATES = (PENDING, UP, DEGRADED, MAINTENANCE, SAFE_MODE, DOWN, AUTH_FAILED, TLS_MISMATCH, IDENTITY_CHANGED,
          UNSUPPORTED)
# no request leaves for these until a console_admin confirms (instances.revision moves)
SUSPENDED = frozenset({TLS_MISMATCH, IDENTITY_CHANGED})
# the instance answered: what is shown was read at the last poll
ANSWERING = frozenset({UP, DEGRADED, MAINTENANCE, SAFE_MODE})
# reading them again needs nothing of the instance: the values shown are those of the last answer
KEPT_VALUES = frozenset({DOWN, AUTH_FAILED, TLS_MISMATCH, IDENTITY_CHANGED})

DOWN_AFTER = 3   # consecutive failures to connect before `down`
CONFIRMED = "confirmed"
UNCONFIRMED = "unconfirmed"

# typed causes of an answer; a failure's cause is the instance client's code (instance_client.errors)
OK = "ok"
HEALTH_DEGRADED = "healthDegraded"
NODE_LATE = "nodeLate"
HEALTH_MAINTENANCE = "maintenance"
IDENTITY = "identityChanged"
KEY_MISSING_SCOPE = "keyMissingScope"
# the causes of auth_failed given by a 403 of the state route (of_refusal)
REFUSAL_CAUSES = frozenset({KEY_MISSING_SCOPE, errors.INVALID})

_BY_ERROR = {
    errors.TLS_MISMATCH: TLS_MISMATCH, errors.TLS_UNTRUSTED: TLS_MISMATCH,
    errors.UNAUTHORIZED: AUTH_FAILED, errors.FORBIDDEN_NETWORK: AUTH_FAILED, errors.FORBIDDEN_ALLOWLIST: AUTH_FAILED,
    errors.SAFE_MODE: SAFE_MODE,
    errors.NO_ROUTE: UNSUPPORTED, errors.SCHEMA: UNSUPPORTED,
}
MAX_TEXT = 200
MAX_DATA = 64 * 1024


@dataclass(frozen=True)
class Judgement:
    state: str | None   # None: a transient failure below DOWN_AFTER keeps the previous state
    cause: str


def of_answer(data, known_id):
    """The state an answer gives, and whether the identity is confirmed."""
    # an id is_instance_id refuses can be neither accepted nor confirmed: it is read as absent
    reported = data.get("instance_id")
    reported = reported if is_instance_id(reported) else None
    if known_id and reported and reported != known_id:
        return Judgement(IDENTITY_CHANGED, IDENTITY), UNCONFIRMED
    identity = CONFIRMED if known_id and reported == known_id else UNCONFIRMED
    health = (data.get("health") or {}).get("status")
    nodes = (data.get("mode") or {}).get("nodes") or []
    if health == "maintenance":
        return Judgement(MAINTENANCE, HEALTH_MAINTENANCE), identity
    if health == "degraded":
        return Judgement(DEGRADED, HEALTH_DEGRADED), identity
    if any(isinstance(n, dict) and n.get("stale") is True for n in nodes):
        return Judgement(DEGRADED, NODE_LATE), identity
    if health == "ok":
        return Judgement(UP, OK), identity
    return Judgement(UNSUPPORTED, errors.SCHEMA), identity


def is_refusal(code, status):
    """A 403 the client could not type (a scope missing on UCM): the instance answered, it refused."""
    return code == errors.INVALID and status == 403


def is_connection_failure(code, status=None):
    """No usable answer came back (connection, time limit, unreadable reply): what `down` counts."""
    return code not in _BY_ERROR and not is_refusal(code, status)


def of_refusal(missing):
    """A 403 of the state route: auth_failed, keyMissingScope when the key read again lacks a scope."""
    return Judgement(AUTH_FAILED, KEY_MISSING_SCOPE if missing else errors.INVALID)


def of_error(code, failures):
    """`failures`: consecutive connection failures, this one included."""
    state = _BY_ERROR.get(code)
    if state is not None:
        return Judgement(state, code)
    return Judgement(DOWN if failures >= DOWN_AFTER else None, code)


# --- the state kept ----------------------------------------------------------------------------------------

# objects whose keys the instance names (one per check): kept as a map, each value on the union of the checks
_MAPS = {("health", "checks")}


def _project(shape, value, path=()):
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        return clean(value, MAX_TEXT)
    if isinstance(value, list):
        items = shape.items
        return [_project(items, v, path) for v in value] if items is not None else []
    if isinstance(value, dict):
        if path in _MAPS:
            inner = _union_of(shape)
            return {clean(k, 64): _project(inner, v, path + ("*",)) for k, v in list(value.items())[:32]
                    if isinstance(v, dict)}
        return {k: _project(sub, value[k], path + (k,)) for k, sub in shape.fields.items() if k in value}
    return None


def _union_of(shape):
    merged = schema.Shape()
    for sub in shape.fields.values():
        merged.types |= sub.types
        for k, f in sub.fields.items():
            merged.fields.setdefault(k, f)
    return merged


def kept(data):
    """What the instance answered, reduced to the contract's fields, text bounded and made safe; JSON."""
    out = json.dumps(_project(schema.STATE, data), separators=(",", ":"))
    return out if len(out) <= MAX_DATA else None
