"""The audit chain: entries made safe, appended under the lock of the chain head, and verified."""
import datetime
import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass

from flask import current_app
from sqlalchemy import func, insert, select, update

from .. import db
from ..audit_sink import RESULTS
from ..safe_text import clean
from .model import audit_head, audit_log

GENESIS = "0" * 64
# the fields an entry's hash covers; its rank is bound by the chain itself
CANONICAL_FIELDS = (
    "at", "actor", "role", "address", "user_agent", "action", "result", "instance_id", "instance_name", "details",
)
TEXT_LIMIT = 256
DETAILS_LIMIT = 64 * 1024
_MAX_DEPTH = 8
_MAX_ITEMS = 1024
_ACTION = re.compile(r"^[a-z][a-z0-9_.]{0,63}$")
_BOUNDS = {"actor": 100, "role": 40, "address": 64, "user_agent": 256, "instance_id": 64, "instance_name": 200}

# field names refused anywhere in the details, compared lower-case without separators
DENIED_EXACT = frozenset({"key", "code", "codes", "pin", "authorization", "cookie", "otp"})
DENIED_PARTS = ("password", "passwd", "passphrase", "secret", "apikey", "privatekey", "totp", "credential")
DENIED_SUFFIXES = ("token", "cookie", "otp", "code", "codes", "key", "pwd", "recoverycodes", "backupcodes")
# names that end like a secret but never hold one
ALLOWED_EXACT = frozenset({"reason", "reasoncode", "errorcode", "statuscode", "exitcode", "publickey"})

_URL_USERINFO = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^/@\s:]*):[^/@\s]*@")
_URL_PARAM = re.compile(r"([?&;])([^=&#;\s]+)=([^&#;\s]*)")


class AuditError(RuntimeError):
    """An entry that cannot be written; the action that asked for it fails with it."""


class DeniedField(AuditError, ValueError):
    pass


@dataclass(frozen=True)
class Verdict:
    valid: bool
    count: int
    first_bad_rank: int | None = None
    reason: str | None = None

    def as_dict(self):
        return asdict(self)


def denied(name):
    norm = re.sub(r"[^a-z0-9]", "", str(name).lower())
    if norm in ALLOWED_EXACT:
        return False
    return norm in DENIED_EXACT or any(p in norm for p in DENIED_PARTS) or norm.endswith(DENIED_SUFFIXES)


def _redact(text):
    text = _URL_USERINFO.sub(lambda m: f"{m.group(1)}{m.group(2)}:***@", text)
    return _URL_PARAM.sub(lambda m: f"{m.group(1)}{m.group(2)}=***" if denied(m.group(2)) else m.group(0), text)


def _safe(value, depth=0):
    if depth > _MAX_DEPTH:
        raise AuditError("audit details are nested too deep")
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        # a verifier in any language must reproduce the canonical form: no float in it
        return repr(value) if math.isfinite(value) else None
    if isinstance(value, str):
        return clean(_redact(value), TEXT_LIMIT)
    if isinstance(value, (list, tuple)):
        if len(value) > _MAX_ITEMS:
            raise AuditError("an audit detail list is too long")
        return [_safe(v, depth + 1) for v in value]
    if isinstance(value, dict):
        if len(value) > _MAX_ITEMS:
            raise AuditError("an audit detail object is too large")
        out = {}
        for key, item in value.items():
            if denied(key):
                raise DeniedField(f"audit details may not carry the field {clean(key, 60)!r}")
            out[clean(str(key), 100)] = _safe(item, depth + 1)
        return out
    raise AuditError(f"audit details may not hold a {type(value).__name__}")


def _text(value, limit):
    return None if value is None else clean(_redact(str(value)), limit)


def dumps(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def prepare(entry):
    """The fields of an entry, checked and bounded; raises before anything is written."""
    action, result = entry.get("action"), entry.get("result")
    if not isinstance(action, str) or not _ACTION.match(action):
        raise AuditError(f"not an audit action code: {clean(str(action), 60)!r}")
    if result not in RESULTS:
        raise AuditError(f"unknown audit result {clean(str(result), 20)!r}")
    details = entry.get("details")
    details = None if details is None else _safe(details)
    if details is not None and len(dumps(details).encode()) > DETAILS_LIMIT:
        raise AuditError("audit details are too large")
    fields = {name: _text(entry.get(name), limit) for name, limit in _BOUNDS.items()}
    fields["actor"] = fields["actor"] or "system"
    fields.update(action=action, result=result, details=details)
    return fields


def canonical(entry):
    return dumps({k: entry.get(k) for k in CANONICAL_FIELDS})


def digest(prev_hash, entry):
    return hashlib.sha256((prev_hash + "\n" + canonical(entry)).encode("utf-8")).hexdigest()


def now():
    t = datetime.datetime.now(datetime.UTC)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def _lock_head(conn):
    """The head row, held until the transaction ends: one writer at a time on the chain."""
    stmt = select(audit_head.c.rank, audit_head.c.hash).where(audit_head.c.id == 1)
    if conn.dialect.name == "sqlite":
        # SQLite: the whole transaction must hold the write lock from its BEGIN
        if not conn.get_execution_options().get("sqlite_immediate"):
            raise AuditError("an audit entry needs a connection opened with sqlite_immediate=True")
    else:
        stmt = stmt.with_for_update()
    return conn.execute(stmt).one()


def append(conn, entry):
    """Append one entry inside the caller's transaction; it commits or rolls back with the action."""
    if not conn.in_transaction():
        raise AuditError("an audit entry is written inside a transaction")
    fields = prepare(entry)
    head = _lock_head(conn)
    fields["at"] = now()
    rank, prev = head.rank + 1, head.hash
    digest_ = digest(prev, fields)
    conn.execute(insert(audit_log).values(
        rank=rank, occurred_at=fields["at"], actor=fields["actor"], role=fields["role"],
        address=fields["address"], user_agent=fields["user_agent"], action=fields["action"],
        result=fields["result"], instance_id=fields["instance_id"], instance_name=fields["instance_name"],
        details=None if fields["details"] is None else dumps(fields["details"]),
        prev_hash=prev, hash=digest_,
    ))
    conn.execute(update(audit_head).where(audit_head.c.id == 1).values(rank=rank, hash=digest_))
    return {"rank": rank, **fields, "prev_hash": prev, "hash": digest_}


def write(engine, entry):
    """Append one entry in a transaction of its own."""
    with engine.connect().execution_options(sqlite_immediate=True) as conn:
        with conn.begin():
            return append(conn, entry)


class DatabaseSink:
    """The audit_sink of the console once this package is registered."""

    def write(self, entry, conn=None):
        if conn is not None:
            return append(conn, entry)
        return write(db.engine_of(current_app), entry)


def from_row(row):
    """A stored row as an entry: `at` for occurred_at, details parsed (kept as text when it does not parse)."""
    row = dict(row._mapping) if hasattr(row, "_mapping") else dict(row)
    details = row.get("details")
    if details is not None:
        try:
            details = json.loads(details)
        except ValueError:
            pass
    return {
        "rank": row["rank"], "at": row["occurred_at"], "actor": row["actor"], "role": row["role"],
        "address": row["address"], "user_agent": row["user_agent"], "action": row["action"],
        "result": row["result"], "instance_id": row["instance_id"], "instance_name": row["instance_name"],
        "details": details, "prev_hash": row["prev_hash"], "hash": row["hash"],
    }


def verify(entries, head, genesis=GENESIS):
    """Walk the chain from its start; the verdict names the first rank at fault and why."""
    prev, expected = genesis, 1
    for entry in entries:
        if entry.get("rank") != expected:
            return Verdict(False, expected - 1, expected, "missing")
        if entry.get("prev_hash") != prev:
            return Verdict(False, expected - 1, expected, "broken_link")
        if digest(prev, entry) != entry.get("hash"):
            return Verdict(False, expected - 1, expected, "altered")
        prev = entry["hash"]
        expected += 1
    count = expected - 1
    if head["rank"] > count:
        return Verdict(False, count, count + 1, "missing")
    if head["rank"] < count:
        return Verdict(False, count, head["rank"] + 1, "beyond_head")
    if head["hash"] != prev:
        return Verdict(False, count, max(count, 1), "altered")
    return Verdict(True, count)


PAGE = 1000


def read_head(conn):
    row = conn.execute(select(audit_head.c.rank, audit_head.c.hash).where(audit_head.c.id == 1)).one()
    return {"rank": row.rank, "hash": row.hash}


def read_page(conn, after, last_rank, conds=()):
    """Up to PAGE entries of rank above `after` and up to `last_rank` that meet `conds`, in order."""
    return [from_row(row) for row in conn.execute(
        select(audit_log).where(audit_log.c.rank > after, audit_log.c.rank <= last_rank, *conds)
        .order_by(audit_log.c.rank).limit(PAGE)
    ).all()]


def iter_entries(conn, last_rank):
    """Entries of rank 1 to last_rank, in order, read page by page."""
    after = 0
    while after < last_rank:
        page = read_page(conn, after, last_rank)
        if not page:
            return
        yield from page
        after = page[-1]["rank"]


def verify_database(engine):
    with engine.connect() as conn:
        head = read_head(conn)
        verdict = verify(iter_entries(conn, head["rank"]), head)
        if not verdict.valid:
            return verdict
        # a row past the head was not written by a writer of the chain
        top = conn.execute(select(func.max(audit_log.c.rank))).scalar() or 0
        latest = read_head(conn)
        if top > latest["rank"]:
            return Verdict(False, verdict.count, latest["rank"] + 1, "beyond_head")
        return verdict


def verify_export(doc):
    """Verify a JSON export on its own."""
    return verify(doc.get("entries", []), doc["head"], doc.get("genesis", GENESIS))
