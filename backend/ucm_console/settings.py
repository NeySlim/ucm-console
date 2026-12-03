"""Registry of console settings: define(key, type, default, bounds), get, set, and GET|PUT /api/v1/settings."""
import datetime
import ipaddress
import json
from dataclasses import dataclass

from flask import Blueprint, current_app, g, request
from sqlalchemy import text

from . import audit_sink, db
from .policy import policy
from .safe_text import clean

TYPES = ("int", "bool", "str", "networks", "address")
ALLOWED_NETWORKS = "access.allowed_networks"
CONSOLE_ADDRESS = "console.address"
REGISTRY = {}
# the width of settings.key (migration 001)
KEY_MAX = 100


class SettingError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Definition:
    key: str
    type: str
    # a value, or a callable that receives the Config
    default: object
    # int: (min, max); str: (min length, max length); networks: (min count, max count)
    bounds: tuple | None = None


def define(key, type, default, bounds=None):
    if type not in TYPES:
        raise ValueError(f"unknown setting type {type!r}")
    if key in REGISTRY:
        raise ValueError(f"setting {key!r} is already defined")
    if not key or len(key) > KEY_MAX:
        raise ValueError(f"a setting key holds 1 to {KEY_MAX} characters")
    REGISTRY[key] = Definition(key, type, default, bounds)
    return REGISTRY[key]


def _within(defn, size):
    if defn.bounds is None:
        return True
    low, high = defn.bounds
    return low <= size <= high


def validate(defn, value):
    """The normalised value, or SettingError('invalid_setting')."""
    bad = SettingError("invalid_setting", f"{defn.key}: value out of type or bounds")
    if defn.type == "int":
        if isinstance(value, bool) or not isinstance(value, int) or not _within(defn, value):
            raise bad
        return value
    if defn.type == "bool":
        if not isinstance(value, bool):
            raise bad
        return value
    if defn.type == "str":
        if not isinstance(value, str) or not _within(defn, len(value)):
            raise bad
        return value
    if defn.type == "address":
        # one IP address, or empty: unset
        if not isinstance(value, str):
            raise bad
        if not value:
            return value
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            raise bad from None
    if not isinstance(value, list) or not _within(defn, len(value)):
        raise bad
    out = []
    for item in value:
        if not isinstance(item, str):
            raise bad
        try:
            network = str(ipaddress.ip_network(item.strip(), strict=False))
        except ValueError:
            raise SettingError("invalid_setting", f"{defn.key}: {clean(item, 60)!r} is not a network") from None
        if network not in out:
            out.append(network)
    return out


def _definition(key):
    if key not in REGISTRY:
        raise SettingError("unknown_setting", f"unknown setting {clean(key, 100)!r}")
    return REGISTRY[key]


def _default(defn):
    if callable(defn.default):
        return defn.default(current_app.extensions["ucm_console.config"])
    return defn.default


def _read(conn, key):
    row = conn.execute(text("SELECT value FROM settings WHERE key = :k"), {"k": key}).first()
    return json.loads(row[0]) if row else None


def get(key, conn=None):
    """The value of `key`; read on `conn` when given: a caller holding a read must not open a second connection
    (on SQLite it would wait behind a writer that waits for the first)."""
    defn = _definition(key)
    if conn is not None:
        stored = _read(conn, key)
    else:
        with db.engine().connect() as own:
            stored = _read(own, key)
    return _default(defn) if stored is None else stored


def get_all():
    with db.engine().connect() as conn:
        out = {}
        for key, defn in sorted(REGISTRY.items()):
            stored = _read(conn, key)
            out[key] = _default(defn) if stored is None else stored
    return out


def set_many(values, on_write=None):
    """Validate every value first, then write them in one transaction; return (before, after).

    `on_write(conn, before, after)` runs inside that transaction: its failure undoes the change.
    """
    if not isinstance(values, dict) or not values:
        raise SettingError("invalid_body", "Send an object of settings.")
    clean_values = {key: validate(_definition(key), value) for key, value in values.items()}
    before = {key: get(key) for key in clean_values}
    now = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        for key, value in clean_values.items():
            conn.execute(
                text("INSERT INTO settings (key, value, updated_at) VALUES (:k, :v, :t) "
                     "ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at"),
                {"k": key, "v": json.dumps(value), "t": now},
            )
        if on_write is not None:
            on_write(conn, before, clean_values)
    return before, clean_values


def set(key, value):
    return set_many({key: value})


def reset(key, on_write=None):
    """Forget the stored value: the default applies again. `on_write(conn, before, after)` as in set_many,
    called only when a stored value was removed (nothing changed, nothing to record)."""
    defn = _definition(key)
    before = {key: get(key)}
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        removed = conn.execute(text("DELETE FROM settings WHERE key = :k"), {"k": key}).rowcount
        after = {key: _default(defn)}
        if on_write is not None and removed:
            on_write(conn, before, after)
    return before, after


def _networks_default(config):
    return [str(n) for n in config.allowed_networks]


# empty list: every address may reach the console
define(ALLOWED_NETWORKS, "networks", _networks_default, (0, 256))
# the address instances see the console come from; empty: the interface names no address
define(CONSOLE_ADDRESS, "address", "")

bp = Blueprint("settings", __name__, url_prefix="/api/v1")


@bp.get("/settings")
@policy(action="settings.read", role="console_admin")
def read_settings():
    from .http import ok

    return ok(get_all())


@bp.get("/settings/about")
@policy(action="settings.read", role="console_admin")
def about_console():
    """Where the encryption key came from (env, file, or none), never the key itself."""
    from .http import ok

    return ok({"key_source": current_app.extensions["ucm_console.config"].key_source})


def _keeps_caller(networks):
    addr = g.get("client_address")
    return not networks or (addr is not None and any(addr in ipaddress.ip_network(n) for n in networks))


@bp.put("/settings")
@policy(action="settings.update", role="console_admin", fresh_code=True)
def update_settings():
    from .http import error, ok

    body = request.get_json(silent=True)
    try:
        if isinstance(body, dict) and ALLOWED_NETWORKS in body:
            networks = validate(_definition(ALLOWED_NETWORKS), body[ALLOWED_NETWORKS])
            if not _keeps_caller(networks):
                raise SettingError("would_lock_out", "This access list would exclude your own address.")
        # the entry is written in the transaction of the change: no entry, no change
        set_many(body, on_write=lambda conn, before, after: audit_sink.record(
            "settings_changed", "ok", details={"before": before, "after": after}, conn=conn))
    except SettingError as exc:
        keys = [clean(k, 100) for k in body] if isinstance(body, dict) else []
        audit_sink.record("settings_changed", "refused", details={"keys": keys, "reason": exc.code})
        return error(exc.code, exc.message, 400)
    return ok(get_all())
