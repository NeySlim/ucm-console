"""Routes of the collector: its own state, an instance's last state and history, and "poll now"."""
import datetime
import json
import secrets

from flask import g, request
from sqlalchemy import bindparam, text
from sqlalchemy.exc import IntegrityError

from .. import audit_sink, db, settings
from ..auth import clock
from ..http import error, ok
from ..inventory import store
from ..policy import policy
from ..rbac import instances_in_view
from . import bp, lease, states
from .poll import state_row, suspended
from .scheduler import PERIOD, RETENTION

POLL_NOW_EVERY = 10     # seconds between two "poll now" of one instance
LATE_AFTER = 3          # periods without a full round before the collector is reported late
HISTORY_LIMIT = 1000


def _iso(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.UTC).isoformat(timespec="seconds") if epoch else None


@bp.get("/collector")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def collector_status():
    period = settings.get(PERIOD)
    with db.engine().connect() as conn:
        held = lease.status(conn)
        ids = instances_in_view(g.operator, request.args.get("scope"), conn)
        answering = conn.execute(text(
            "SELECT COUNT(*) FROM instance_state WHERE instance_id IN :ids AND state IN :answering").bindparams(
            bindparam("ids", expanding=True), bindparam("answering", expanding=True)),
            {"ids": ids or [-1], "answering": sorted(states.ANSWERING)}).scalar_one()
    # read on the lease clock, which wrote them
    if held is None or held["expires_at"] <= held["now"]:
        state = "stopped"
    elif held["last_round_at"] is None or held["now"] - held["last_round_at"] > LATE_AFTER * period * 1000:
        state = "late"
    else:
        state = "running"
    last = held["last_round_at"] / 1000 if held and held["last_round_at"] else None
    return ok({"state": state, "last_round_at": _iso(last), "period_seconds": period,
               "instances": {"answering": answering, "total": len(ids)}})


def _flags(value):
    try:
        return json.loads(value) if value else []
    except ValueError:
        return []


def state_view(ident, row, current, now, period):
    """What the console last knew of an instance, with its age; never presented as fresh once it is old."""
    if current is None:
        return {"instance_id": ident, "state": states.PENDING, "cause": None, "detail": None, "since": None,
                "last_poll_at": None, "last_answer_at": None, "age_seconds": None, "fresh": False, "failures": 0,
                "next_poll_at": None, "certificate_expires_at": None, "identity": None, "suspended": False,
                "data": None, "key": {"checked_at": None, "flags": []}}
    answered = current["last_answer_at"]
    age = max(0, now - answered) if answered else None
    fresh = (current["state"] in states.ANSWERING and answered is not None and answered == current["last_poll_at"]
             and age <= 2 * period)
    return {
        "instance_id": ident, "state": current["state"], "cause": current["cause"], "detail": current["detail"],
        "since": _iso(current["since"]), "last_poll_at": _iso(current["last_poll_at"]),
        "last_answer_at": _iso(answered), "age_seconds": age, "fresh": fresh, "failures": current["failures"],
        "next_poll_at": _iso(current["next_poll_at"]), "certificate_expires_at": _iso(current["cert_expires_at"]),
        "identity": current["identity"], "suspended": suspended(row["revision"], current),
        "data": json.loads(current["data"]) if current["data"] else None,
        "key": {"checked_at": _iso(current["key_checked_at"]), "flags": _flags(current["key_flags"])},
    }


@bp.get("/instances/<int:instance_id>/state")
@policy(action="fleet.read", role="fleet_viewer", scope="instance")
def instance_state(instance_id):
    with db.engine().connect() as conn:
        row = store.row(conn, instance_id)
        current = state_row(conn, instance_id) if row else None
    if row is None:
        return error("not_found", "Not found.", 404)
    return ok(state_view(instance_id, row, current, clock.now(), settings.get(PERIOD)))


@bp.get("/instances/<int:instance_id>/history")
@policy(action="fleet.read", role="fleet_viewer", scope="instance")
def instance_history(instance_id):
    days = settings.get(RETENTION)
    with db.engine().connect() as conn:
        if store.row(conn, instance_id) is None:
            return error("not_found", "Not found.", 404)
        found = conn.execute(text(
            "SELECT at, from_state, to_state, cause FROM state_transitions WHERE instance_id = :i AND at >= :since "
            "ORDER BY at DESC, id DESC LIMIT :n"),
            {"i": instance_id, "since": clock.now() - days * 86400, "n": HISTORY_LIMIT}).mappings().all()
    return ok({"retention_days": days, "transitions": [
        {"at": _iso(r["at"]), "from": r["from_state"], "to": r["to_state"], "cause": r["cause"]} for r in found]})


@bp.post("/instances/<int:instance_id>/poll")
@policy(action="instances.poll", role="fleet_operator", scope="instance")
def poll_now(instance_id):
    now = clock.now()
    operator = getattr(g.get("operator"), "id", None)
    refusal = None
    try:
        with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
            row = store.row(conn, instance_id)
            if row is None:
                return error("not_found", "Not found.", 404)
            if suspended(row["revision"], state_row(conn, instance_id)):
                refusal = ("suspended", "A console_admin must confirm this instance before it is polled again.", 409)
            elif not row["api_key_sealed"]:
                refusal = ("key_missing", "This instance has no key: paste one first.", 409)
            else:
                # one statement: two requests at once cannot both pass the limit
                taken = conn.execute(text(
                    "INSERT INTO poll_requests (instance_id, requested_at, requested_by, token) "
                    "VALUES (:i, :now, :by, :token) "
                    "ON CONFLICT (instance_id) DO UPDATE SET requested_at = excluded.requested_at, "
                    "requested_by = excluded.requested_by, token = excluded.token "
                    "WHERE poll_requests.requested_at <= :limit"),
                    {"i": instance_id, "now": now, "by": operator if isinstance(operator, int) else None,
                     "token": secrets.token_hex(16), "limit": now - POLL_NOW_EVERY}).rowcount
                if taken != 1:
                    refusal = ("too_many_requests", f"This instance was asked less than {POLL_NOW_EVERY} s ago.",
                               429)
                else:
                    audit_sink.record("poll_requested", "ok", instance=row, conn=conn)
    except IntegrityError:
        return error("not_found", "Not found.", 404)
    if refusal:
        code, message, status = refusal
        audit_sink.record("poll_requested", "refused", instance=row, details={"reason": code})
        resp, _ = error(code, message, status)
        if status == 429:
            resp.headers["Retry-After"] = str(POLL_NOW_EVERY)
        return resp, status
    return ok({"instance_id": instance_id, "requested_at": _iso(now)}, 202)
