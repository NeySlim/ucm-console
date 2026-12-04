"""One poll of one instance: read it, judge the answer, write the result under the lease, then run the callbacks."""
import functools
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import text

from .. import db
from ..crypto import SealError
from ..instance_client import InstanceError, client_for
from ..instance_client.client import LEGACY
from ..inventory import enroll, store, width
from ..safe_text import clean
from . import hooks, states

log = logging.getLogger(__name__)

KEY_EVERY = 3600   # the key is read again once an hour: scopes, networks, expiry
MAX_FLAGGED_KEYS = 20
KEY_UNSEALABLE = "key_unsealable"
STATE_COLUMNS = ("instance_id", "state", "cause", "detail", "since", "last_poll_at", "last_answer_at", "failures",
                 "connect_failures", "next_poll_at", "cert_expires_at", "identity", "data", "key_checked_at", "key_flags", "revision")


@dataclass(frozen=True)
class Outcome:
    instance_id: int
    name: str
    state: str
    previous: str
    cause: str | None
    answered: bool
    failures: int
    identity: str | None
    next_due: float | None = None
    key_flags: tuple = field(default=())
    # the instant of the poll: every callback reads it, none asks the clock again
    polled_at: int | None = None
    # guard(conn), first in each callback's write: LeaseLost once the lease of this poll is gone
    guard: Callable | None = field(default=None, compare=False, repr=False)
    # what a callback leaves for the next ones of the same poll
    shared: dict = field(default_factory=dict, compare=False, repr=False)
    # no usable answer came back (what `down` counts), whatever state the poll left
    connection_failed: bool = False
    # this poll could not unseal the key and asked nothing; the key_unsealable flag outlives a repair
    unsealable: bool = False

    @property
    def changed(self):
        return self.state != self.previous


def state_row(conn, ident):
    found = conn.execute(text(f"SELECT {', '.join(STATE_COLUMNS)} FROM instance_state WHERE instance_id = :i"),
                         {"i": ident}).mappings().first()
    return dict(found) if found else None


def suspended(instance_revision, state):
    """No request leaves for a suspended state until a confirmation has moved the instance's revision."""
    return state is not None and state["state"] in states.SUSPENDED and state["revision"] == instance_revision


def _epoch(when):
    return int(when.timestamp()) if when is not None else None


def _key_flags(client, target, verdict, reading):
    flags = [dict(w) for w in verdict.warnings]
    if verdict.refused:
        # flagged only: the key stays, a console_admin decides
        flags.append({"code": "key_too_wide", "scopes": [clean(s, 100) for s in verdict.refused]})
    if verdict.missing:
        flags.append({"code": "key_missing_scope", "scopes": list(verdict.missing)})
    if not reading.found:
        flags.append({"code": "key_not_found"})
    if reading.generation == LEGACY:
        # 3.1 to 3.4 still list the account's keys: one the console does not hold is reported
        listing = client.list_keys_legacy(target)
        unknown = [clean(r["key_prefix"], 20) for r in listing.rows or ()
                   if isinstance(r.get("key_prefix"), str) and not target.api_key.startswith(r["key_prefix"])]
        if unknown:
            flags.append({"code": "unknown_key", "key_prefixes": unknown[:MAX_FLAGGED_KEYS]})
    return flags


def _reread_key(client, target, ha, now):
    """(columns of `instances` to refresh, flags); the key itself is never erased here."""
    try:
        reading = client.read_key(target)
        verdict = width.judge(reading, ha, int(now))
        flags = _key_flags(client, target, verdict, reading)
    except InstanceError as exc:
        return {}, [{"code": "key_check_failed", "cause": exc.code}]
    columns = {"key_scopes": json.dumps([clean(s, 100) for s in reading.scopes]),
               "key_expires_at": clean(reading.expires_at, 40) if reading.expires_at else None,
               "generation": reading.generation}
    if reading.found:
        columns["key_networks"] = None if reading.allowed_networks is None else json.dumps(
            [clean(n, 64) for n in reading.allowed_networks])
    return columns, flags


def poll(app, lease, ident, clock, next_due=None, client=None):
    """Poll instance `ident` once; the Outcome, or None when nothing was polled or written.

    Raises lease.LeaseLost when the lease ended before the write: then nothing is written and no callback runs."""
    # the token of the lease when the poll starts: a lease lost then taken again meanwhile has another
    token = lease.token
    with app.app_context():
        engine = db.engine_of(app)
        with engine.connect() as conn:
            row = store.row(conn, ident)
            before = state_row(conn, ident) if row else None
        if row is None or suspended(row["revision"], before):
            return None
        try:
            target, unsealed = enroll.target_of(row), True
        except SealError:
            log.error("instance %s: its key cannot be unsealed", ident)
            target, unsealed = None, False
        if target is None and unsealed:
            return None
        client = client or client_for(app)
        now = clock()
        previous = before["state"] if before else states.PENDING
        failures = before["failures"] if before else 0
        # `down` counts only failures to connect or to get an answer; any answer starts the count again
        connect_failures = before["connect_failures"] if before else 0
        values = {
            "cert_expires_at": before["cert_expires_at"] if before else None,
            "identity": before["identity"] if before else None,
            "data": before["data"] if before else None,
            "last_answer_at": before["last_answer_at"] if before else None,
            "key_checked_at": before["key_checked_at"] if before else None,
            "key_flags": before["key_flags"] if before else None,
        }
        instance_columns = {}
        connection_failed = False
        if not unsealed:
            # the instance is asked nothing; the state says why, and the next readable key is checked at once
            judgement = states.Judgement(None, "")
            answered, detail, cert = False, "the key cannot be unsealed with the console key", None
            values.update(key_checked_at=None, key_flags=json.dumps([{"code": KEY_UNSEALABLE}]))
        else:
            try:
                reply = client.read_state(target)
            except InstanceError as exc:
                failures += 1
                status = exc.params.get("status")
                connection_failed = states.is_connection_failure(exc.code, status)
                connect_failures = connect_failures + 1 if connection_failed else 0
                judgement = states.of_error(exc.code, connect_failures)
                answered, detail, cert = False, exc.detail or None, exc.certificate
                if states.is_refusal(exc.code, status):
                    # the key is read again at once: a scope lost on UCM is named, never counted towards `down`
                    columns, flags = _reread_key(client, target, bool(row["ha"]), now)
                    instance_columns.update(columns)
                    values.update(key_checked_at=int(now), key_flags=json.dumps(flags))
                    judgement = states.of_refusal(any(f["code"] == "key_missing_scope" for f in flags))
            else:
                failures = connect_failures = 0
                judgement, identity = states.of_answer(reply.data, row["instance_id"])
                answered, detail, cert = True, None, reply.certificate
                values["identity"] = identity
            # an identity_changed answer comes from another instance: only its state and cause are kept
            if answered and judgement.state != states.IDENTITY_CHANGED:
                values.update(data=states.kept(reply.data), last_answer_at=int(now))
                reported = reply.data.get("instance_id")
                if row["instance_id"] is None and enroll.is_instance_id(reported):
                    # enrolled without an identity: the first one reported is kept, a later change is then seen
                    instance_columns["instance_id"] = reported
                    values["identity"] = states.CONFIRMED
                mode = reply.data.get("mode") or {}
                version = reply.data.get("version")
                instance_columns.update(version=clean(version, 40) if isinstance(version, str) else None,
                                        ha=1 if mode.get("ha") else 0)
                checked = values["key_checked_at"]
                # a key refused at the last poll is read again on the first answer: its flag goes at once
                refused_before = (before is not None and before["state"] == states.AUTH_FAILED
                                  and before["cause"] in states.REFUSAL_CAUSES) \
                    or any(f.get("code") == "key_missing_scope" for f in json.loads(values.get("key_flags") or "[]"))
                if checked is None or now - checked >= KEY_EVERY or refused_before:
                    columns, flags = _reread_key(client, target, bool(mode.get("ha")), now)
                    instance_columns.update(columns)
                    values.update(key_checked_at=int(now), key_flags=json.dumps(flags))
        if cert is not None and judgement.state != states.IDENTITY_CHANGED:
            values["cert_expires_at"] = _epoch(cert.not_after)
        state = judgement.state or previous
        cause = judgement.cause if judgement.state else (before["cause"] if before else None)
        due = next_due(failures) if next_due else None
        values.update(instance_id=ident, state=state, cause=cause, detail=detail,
                      since=int(now) if state != previous or before is None else before["since"],
                      last_poll_at=int(now), failures=failures, connect_failures=connect_failures,
                      next_poll_at=int(due) if due else None,
                      revision=row["revision"])
        if not _write(engine, lease, token, row, values, previous, instance_columns, int(now)):
            return None
        outcome = Outcome(ident, row["name"], state, previous, cause, answered, failures, values["identity"], due,
                          tuple(json.loads(values["key_flags"])) if values["key_flags"] else (), polled_at=int(now),
                          guard=functools.partial(lease.guard, token=token), connection_failed=connection_failed,
                          unsealable=not unsealed)
        hooks.run({"id": ident, "name": row["name"]}, state, outcome)
        return outcome


def _write(engine, lease, token, row, values, previous, instance_columns, now):
    """Everything in one transaction that first checks the lease; False when the instance changed meanwhile."""
    with engine.connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        lease.guard(conn, token)
        # an edit or a confirmation made during the poll wins: what was read belongs to the old revision
        lock = " FOR SHARE" if conn.dialect.name == "postgresql" else ""
        current = conn.execute(text(f"SELECT revision FROM instances WHERE id = :i{lock}"), {"i": row["id"]}).scalar()
        if current is None or current != row["revision"]:
            return False
        changed = {k: v for k, v in instance_columns.items() if row.get(k) != v}
        if "instance_id" in changed and store.duplicate(conn, instance_id=changed["instance_id"]):
            # another enrolled instance reports it: not learnt, the identity stays unconfirmed
            del changed["instance_id"]
            values["identity"] = states.UNCONFIRMED
        names = list(STATE_COLUMNS)
        updates = ", ".join(f"{n} = excluded.{n}" for n in names if n != "instance_id")
        conn.execute(text(f"INSERT INTO instance_state ({', '.join(names)}) VALUES ({', '.join(':' + n for n in names)}) "
                          f"ON CONFLICT (instance_id) DO UPDATE SET {updates}"), values)
        if values["state"] != previous:
            conn.execute(text("INSERT INTO state_transitions (instance_id, at, from_state, to_state, cause) "
                              "VALUES (:i, :at, :f, :t, :c)"),
                         {"i": row["id"], "at": now, "f": previous, "t": values["state"], "c": values["cause"]})
        if changed:
            store.update(conn, row["id"], row["revision"], changed)
    return True
