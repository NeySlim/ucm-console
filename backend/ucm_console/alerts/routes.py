"""Routes of the alerts: the list and the count are computed on the caller's scope; acknowledging closes nothing."""
import datetime

from flask import g, request
from sqlalchemy import bindparam, text

from .. import audit_sink, db
from ..auth import clock
from ..http import error, ok
from ..policy import policy
from ..rbac import instance_or_404, instances_in_view
from . import bp

SEVERITIES = ("action", "watch")
DEFAULT_DAYS = 30
MAX_DAYS = 400


def _iso(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.UTC).isoformat(timespec="seconds") if epoch else None


def _view(row):
    return {"id": row["id"], "instance_id": row["instance_id"], "name": row["name"], "dimension": row["dimension"],
            "nature": row["nature"], "severity": row["severity"],
            "severity_changed_at": _iso(row["severity_changed_at"]), "state": row["state"],
            "opened_at": _iso(row["opened_at"]), "acknowledged_by": row["acknowledged_by"],
            "acknowledged_by_name": row["acknowledged_by_name"],
            "acknowledged_at": _iso(row["acknowledged_at"]), "closed_at": _iso(row["closed_at"]),
            "concordant_reads": row["concordant_reads"]}


# the console's own display name of who acknowledged, null once that operator is removed
SELECT = ("SELECT a.*, i.name, o.display_name AS acknowledged_by_name FROM alerts a "
          "JOIN instances i ON i.id = a.instance_id LEFT JOIN operators o ON o.id = a.acknowledged_by ")


@bp.get("/alerts")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def list_alerts():
    state = request.args.get("state", "open")
    raw = request.args.get("days", str(DEFAULT_DAYS))
    if state not in ("open", "all"):
        return error("invalid_state", "state is open or all.", 400)
    # ASCII only: str.isdigit() admits superscripts, which int() refuses
    if not (raw.isascii() and raw.isdigit()) or not 1 <= int(raw) <= MAX_DAYS:
        return error("invalid_days", f"days is a number from 1 to {MAX_DAYS}.", 400)
    now = clock.now()
    with db.engine().connect() as conn:
        ids = instances_in_view(g.operator, request.args.get("scope"), conn)
        if not ids:
            return ok({"alerts": []})
        # live alerts always; the closed ones of the last `days` days when all are asked for
        where = "a.state <> 'closed'" if state == "open" else "(a.state <> 'closed' OR a.closed_at >= :since)"
        rows = conn.execute(text(
            SELECT + f"WHERE a.instance_id IN :ids AND {where} ORDER BY a.opened_at DESC, a.id DESC")
            .bindparams(bindparam("ids", expanding=True)),
            {"ids": ids, "since": now - int(raw) * 86400}).mappings().all()
    return ok({"alerts": [_view(r) for r in rows]})


@bp.get("/alerts/count")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def count_alerts():
    with db.engine().connect() as conn:
        ids = instances_in_view(g.operator, request.args.get("scope"), conn)
        found = {}
        if ids:
            found = dict(conn.execute(text(
                "SELECT severity, COUNT(*) FROM alerts WHERE state = 'open' AND instance_id IN :ids "
                "GROUP BY severity").bindparams(bindparam("ids", expanding=True)), {"ids": ids}).all())
    by_severity = {s: int(found.get(s, 0)) for s in SEVERITIES}
    return ok({"total": sum(by_severity.values()), "by_severity": by_severity})


@bp.post("/alerts/<int:alert_id>/acknowledge")
@policy(action="alerts.acknowledge", role="fleet_operator", scope="fleet")
def acknowledge(alert_id):
    now = clock.now()
    operator = getattr(g.get("operator"), "id", None)
    with db.engine().connect() as conn:
        found = conn.execute(text("SELECT instance_id FROM alerts WHERE id = :id"), {"id": alert_id}).first()
    # an unknown alert and one outside the scope answer and are audited alike, before the write transaction opens
    instance = instance_or_404(g.operator, None if found is None else found[0])
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        row = conn.execute(text("SELECT id, state, dimension, nature FROM alerts WHERE id = :id"),
                           {"id": alert_id}).mappings().first()
        if row is None:
            return error("not_found", "Not found.", 404)
        if row["state"] == "closed":
            return error("alert_closed", "This alert is closed.", 409)
        if row["state"] == "open":
            conn.execute(text("UPDATE alerts SET state = 'acknowledged', acknowledged_by = :by, "
                              "acknowledged_at = :now WHERE id = :id AND state = 'open'"),
                         {"by": operator if isinstance(operator, int) else None, "now": now, "id": alert_id})
            audit_sink.record("alert_acknowledged", "ok", instance=instance, conn=conn,
                              details={"alert_id": alert_id, "dimension": row["dimension"],
                                       "nature": row["nature"]})
        full = conn.execute(text(SELECT + "WHERE a.id = :id"), {"id": alert_id}).mappings().first()
    return ok(_view(full))
