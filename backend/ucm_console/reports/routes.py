"""Routes of the reports: the catalogue, a preview of the data, and the file itself."""
import datetime

from flask import Response, g, request

from .. import audit_sink, db
from ..auth import clock
from ..http import error, ok
from ..policy import policy
from ..rbac import instances_in_view, scope_of
from . import bp, catalog, csv, pdf, period, texts
from .context import Context, load_instances

PREVIEW_ROWS = 200
MIME = {"pdf": "application/pdf", "csv": "text/csv; charset=utf-8"}


class Refused(Exception):
    def __init__(self, code, message, status):
        super().__init__(message)
        self.response = error(code, message, status)


def _params(body):
    """The request's parameters: the body of a POST over the query string."""
    merged = {k: request.args[k] for k in ("scope", "period", "lang", "format") if k in request.args}
    if isinstance(body, dict):
        merged.update({k: body[k] for k in ("scope", "period", "lang", "format") if k in body})
    return merged


def _text_param(params, name):
    value = params.get(name)
    if value is not None and not isinstance(value, str):
        raise Refused(f"invalid_{name}", f"{name} is text.", 400)
    return value


def _context(nature, params, conn):
    if nature not in catalog.REPORTS:
        raise Refused("not_found", "Not found.", 404)
    if not catalog.allowed(nature, getattr(g.operator, "role", None)):
        raise Refused("forbidden", "This report is for console administrators.", 403)
    lang = texts.resolve(_text_param(params, "lang"), request.headers.get("Accept-Language"))
    now = clock.now()
    try:
        chosen = period.parse(_text_param(params, "period"), datetime.datetime.fromtimestamp(now, datetime.UTC).date())
    except period.PeriodError as exc:
        raise Refused("invalid_period", str(exc), 400) from None
    raw = _text_param(params, "scope")
    label = raw.strip().lower() if raw and raw.strip() else None
    summary = scope_of(g.operator, conn)
    covered = [entry["name"] for entry in summary["labels"]]
    # a label outside the caller's scope is refused like a label that does not exist
    if label is not None and label not in covered:
        raise Refused("unknown_scope", "No such label in your scope.", 404)
    ids = instances_in_view(g.operator, label, conn)
    return Context(conn, g.operator, ids, load_instances(conn, ids), covered, label, summary["whole_fleet"], chosen,
                   now, lang, texts.translator(lang))


def _view(report):
    return {"nature": report.nature, "title": report.title, "description": report.description,
            "language": report.lang, "formats": list(catalog.FORMATS),
            "header": [{"label": label, "value": value} for label, value in report.header],
            "sections": [{"key": s.key, "title": s.title, "columns": s.columns, "note": s.note,
                          "rows": s.rows[:PREVIEW_ROWS], "truncated": len(s.rows) > PREVIEW_ROWS}
                         for s in report.sections]}


@bp.get("/reports")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def list_reports():
    lang = texts.resolve(request.args.get("lang"), request.headers.get("Accept-Language"))
    t = texts.translator(lang)
    today = datetime.datetime.fromtimestamp(clock.now(), datetime.UTC).date()
    return ok({"reports": [{"nature": n, "title": t(f"report.{n}.title"), "description": t(f"report.{n}.description")}
                           for n in catalog.available(getattr(g.operator, "role", None))],
               "formats": list(catalog.FORMATS), "default_period": period.default_period(today).label,
               "language": lang})


@bp.get("/reports/<nature>/preview")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def preview(nature):
    try:
        with db.engine().connect() as conn:
            ctx = _context(nature, _params(None), conn)
            report = catalog.build(nature, ctx)
    except Refused as exc:
        return exc.response
    return ok(_view(report))


@bp.post("/reports/<nature>")
@policy(action="fleet.export", role="fleet_viewer", scope="fleet")
def generate(nature):
    body = request.get_json(silent=True)
    params = _params(body)
    chosen = params.get("format")
    if chosen not in catalog.FORMATS:
        return error("invalid_format", "format is pdf or csv.", 400)
    try:
        with db.engine().connect() as conn:
            ctx = _context(nature, params, conn)
            report = catalog.build(nature, ctx)
    except Refused as exc:
        return exc.response
    data = pdf.render(report) if chosen == "pdf" else csv.render(report)
    audit_sink.record("report_generated", "ok", details={
        "nature": nature, "scope": ctx.label, "period": ctx.period.label, "format": chosen,
        "instances": len(ctx.ids)})
    resp = Response(data, mimetype=MIME[chosen])
    resp.headers["Content-Disposition"] = f'attachment; filename="{nature}-{ctx.period.label}.{chosen}"'
    resp.headers["Cache-Control"] = "no-store"
    return resp
