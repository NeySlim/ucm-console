"""GET /aggregates: the daily rows of the instances in the caller's scope, over a range of days."""
import datetime

from flask import g, request
from sqlalchemy import bindparam, text

from .. import db
from ..auth import clock
from ..history import KEEP_DAYS
from ..http import error, ok
from ..policy import policy
from ..rbac import instance_or_404, instances_in_view
from . import bp
from .daily import COLUMNS, FIGURES, day_of

DEFAULT_DAYS = 30


def _day(value):
    try:
        return datetime.date.fromisoformat(value).isoformat() if len(value) == 10 else None
    except ValueError:
        return None


@bp.get("/aggregates")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def aggregates():
    today = day_of(clock.now())
    end = _day(request.args.get("to", today))
    first_default = (datetime.date.fromisoformat(end or today) - datetime.timedelta(days=DEFAULT_DAYS - 1)).isoformat()
    start = _day(request.args.get("from", first_default))
    if end is None or start is None:
        return error("invalid_day", "from and to are days written YYYY-MM-DD.", 400)
    if start > end or (datetime.date.fromisoformat(end) - datetime.date.fromisoformat(start)).days > KEEP_DAYS:
        return error("invalid_range", f"from is not after to, and the range is at most {KEEP_DAYS} days.", 400)
    wanted = request.args.get("instance")
    # ASCII only: str.isdigit() admits superscripts, which int() refuses
    if wanted is not None and not (wanted.isascii() and wanted.isdigit()):
        return error("invalid_instance", "instance is the number of an instance.", 400)
    if wanted is not None:
        # a hidden instance answers, and is audited, like an unknown one
        instance_or_404(g.operator, int(wanted))
    with db.engine().connect() as conn:
        ids = instances_in_view(g.operator, request.args.get("scope"), conn)
        if wanted is not None:
            # in scope, but outside the label the interface chose
            if int(wanted) not in ids:
                return error("not_found", "Not found.", 404)
            ids = [int(wanted)]
        columns = ["polls", "answers", *FIGURES, *COLUMNS.values()]
        found = conn.execute(text(
            f"SELECT instance_id, day, {', '.join(columns)} FROM daily_aggregates "
            "WHERE instance_id IN :ids AND day >= :a AND day <= :b ORDER BY day, instance_id").bindparams(
            bindparam("ids", expanding=True)), {"ids": ids or [-1], "a": start, "b": end}).mappings().all()
    rows = []
    for r in found:
        row = {k: r[k] for k in ("instance_id", "day", "polls", "answers", "version", "on_current_version",
                                 "backup_age_hours", "backup_in_objective", "objective_hours")}
        row["on_current_version"] = None if r["on_current_version"] is None else bool(r["on_current_version"])
        row["backup_in_objective"] = None if r["backup_in_objective"] is None else bool(r["backup_in_objective"])
        row["verdicts"] = {d: r[c] for d, c in COLUMNS.items()}
        rows.append(row)
    return ok({"from": start, "to": end, "aggregates": rows})
