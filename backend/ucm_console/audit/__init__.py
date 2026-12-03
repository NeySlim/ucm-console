"""Chained audit log: read, filter, verify and export; no route edits or deletes an entry."""
import datetime
import re

from flask import Blueprint, request
from sqlalchemy import func, or_, select

from .. import audit_sink, db
from ..http import error, ok
from ..policy import policy
from . import chain, export
from .model import audit_log

bp = Blueprint("audit", __name__, url_prefix="/api/v1")

PER_PAGE = 50
MAX_PER_PAGE = 200
MAX_PAGE = 100000
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FILTERS = ("q", "action", "result", "operator", "instance", "from", "to")
_SEARCHED = ("actor", "action", "address", "user_agent", "instance_id", "instance_name", "details")


@bp.record_once
def _plug(state):
    audit_sink.set_sink(state.app, chain.DatabaseSink())


class InvalidFilter(ValueError):
    pass


def _stamp(value, end):
    """An ISO 8601 date or instant as stored; a date alone covers its whole day."""
    text = value.strip()
    try:
        if _DATE.match(text):
            day = datetime.datetime.combine(datetime.date.fromisoformat(text), datetime.time(), datetime.UTC)
            return (day + datetime.timedelta(days=1) if end else day), end
        instant = datetime.datetime.fromisoformat(text)
    except ValueError:
        raise InvalidFilter(f"not an ISO 8601 date: {text[:40]!r}") from None
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=datetime.UTC)
    return instant.astimezone(datetime.UTC), False


def _fmt(instant):
    return instant.strftime("%Y-%m-%dT%H:%M:%S.") + f"{instant.microsecond // 1000:03d}Z"


def _int(args, name, default, low, high):
    raw = args.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise InvalidFilter(f"{name} is not a number") from None
    if not low <= value <= high:
        raise InvalidFilter(f"{name} must be between {low} and {high}")
    return value


def _like(text):
    escaped = text.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _conditions(args):
    c = audit_log.c
    conds = []
    for name, column in (("action", c.action), ("operator", c.actor), ("instance", c.instance_id)):
        if args.get(name):
            conds.append(column == args[name][:100])
    result = args.get("result")
    if result:
        if result not in audit_sink.RESULTS:
            raise InvalidFilter("result is one of " + ", ".join(audit_sink.RESULTS))
        conds.append(c.result == result)
    if args.get("q"):
        pattern = _like(args["q"][:200])
        conds.append(or_(*(func.lower(c[name]).like(pattern, escape="\\") for name in _SEARCHED)))
    if args.get("from"):
        start, _ = _stamp(args["from"], end=False)
        conds.append(c.occurred_at >= _fmt(start))
    if args.get("to"):
        stop, exclusive = _stamp(args["to"], end=True)
        conds.append(c.occurred_at < _fmt(stop) if exclusive else c.occurred_at <= _fmt(stop))
    return conds


@bp.get("/audit")
@policy(action="audit.read", role="console_admin")
def list_entries():
    try:
        conds = _conditions(request.args)
        page = _int(request.args, "page", 1, 1, MAX_PAGE)
        per_page = _int(request.args, "per_page", PER_PAGE, 1, MAX_PER_PAGE)
    except InvalidFilter as exc:
        return error("invalid_filter", str(exc), 400)
    with db.engine().connect() as conn:
        total = conn.execute(select(func.count()).select_from(audit_log).where(*conds)).scalar_one()
        found = conn.execute(
            select(audit_log).where(*conds).order_by(audit_log.c.rank.desc())
            .limit(per_page).offset((page - 1) * per_page)
        ).all()
    return ok({"entries": [chain.from_row(r) for r in found], "total": total, "page": page, "per_page": per_page})


@bp.get("/audit/<int:rank>")
@policy(action="audit.read", role="console_admin")
def get_entry(rank):
    with db.engine().connect() as conn:
        row = conn.execute(select(audit_log).where(audit_log.c.rank == rank)).first()
    if row is None:
        return error("not_found", "Not found.", 404)
    return ok(chain.from_row(row))


@bp.post("/audit/verify")
@policy(action="audit.verify", role="console_admin")
def verify():
    verdict = chain.verify_database(db.engine())
    audit_sink.record("audit_verified", "ok", details=verdict.as_dict())
    return ok(verdict.as_dict())


# the export's own entry is written first, so the export carries it
@bp.get("/audit/export.csv")
@policy(action="audit.export", role="console_admin")
def export_csv():
    try:
        conds = _conditions(request.args)
    except InvalidFilter as exc:
        return error("invalid_filter", str(exc), 400)
    details = {"format": "csv"}
    kept = {k: request.args[k][:200] for k in _FILTERS if request.args.get(k)}
    if kept:
        details["filter"] = kept
    audit_sink.record("audit_exported", "ok", details=details)
    return export.response(db.engine(), "csv", conds)


@bp.get("/audit/export.json")
@policy(action="audit.export", role="console_admin")
def export_json():
    audit_sink.record("audit_exported", "ok", details={"format": "json"})
    return export.response(db.engine(), "json")
