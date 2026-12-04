"""Routes of the posture: overview, one instance, expiries, backups, versions and objectives.

Every figure is computed on the caller's scope (`?scope=<label>` narrows it); the current version is computed on
the whole fleet, and its source is named only to whom sees that instance."""
from flask import g, request

from .. import audit_sink, db
from ..auth import clock
from ..http import error, ok
from ..inventory import labels as label_store
from ..inventory import store
from ..inventory.labels import LabelError
from ..policy import policy
from ..rbac import instances_in_view, visible_instances
from ..safe_text import clean
from . import bp, expiry, objectives, queue, reading
from .rules import ACTION, DEFAULT_HORIZON, EXPIRY_HORIZONS, FLEET_DIMENSIONS, VERDICTS, WATCH


def _in_view(conn):
    return instances_in_view(g.operator, request.args.get("scope"), conn)


def _current(conn, versions):
    """The current versions with their source named only when the caller sees it; flagged values likewise."""
    seen = set(visible_instances(g.operator, conn))
    named = {v["instance_id"] for v in versions[0].values()} | {f["instance_id"] for f in versions[1]}
    names = {r["id"]: r["name"] for r in store.rows(conn, sorted(seen & named))}
    current = {}
    for channel, v in versions[0].items():
        shown = v["instance_id"] in seen
        current[channel] = {"version": v["version"], "source": v["source"],
                            "instance_id": v["instance_id"] if shown else None,
                            "name": names.get(v["instance_id"]) if shown else None}
    flagged = [{**f, "name": names.get(f["instance_id"])} for f in versions[1] if f["instance_id"] in seen]
    return current, flagged


def _dimensions(r, fleet=True):
    shown = FLEET_DIMENSIONS if fleet else tuple(r.posture["dimensions"])
    return {d: {k: r.posture["dimensions"][d][k] for k in ("verdict", "code", "params")} for d in shown}


def _tally(verdicts):
    out = dict.fromkeys(VERDICTS, 0)
    for v in verdicts:
        out[v] += 1
    return out


def _version(read):
    """The version the last poll read; None when it read none (never the enrolment's nor a kept answer's)."""
    data = read.state.get("data") if read.state.get("fresh") is True else None
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) and version.strip() else None


def _distribution(reads, current):
    """Instances per version read at the last poll, the others apart (None); one figure on the current release
    and its denominator, so the tile and the card count the same instances."""
    counts = {}
    for r in reads:
        version = _version(r)
        counts[version] = counts.get(version, 0) + 1
    currents = {c["version"] for c in current.values()}
    return {"distribution": [{"version": v, "instances": n}
                             for v, n in sorted(counts.items(), key=lambda i: (i[0] is None, i[0] or ""))],
            "on_current": sum(n for v, n in counts.items() if v is not None and v.strip() in currents),
            "read": sum(n for v, n in counts.items() if v is not None), "unread": counts.get(None, 0)}


def _text(value):
    return clean(value, 40) if isinstance(value, str) and value.strip() else None


def _package(data):
    install = data.get("install") if isinstance(data.get("install"), dict) else {}
    return _text(install.get("family"))


def _database(data):
    found = data.get("database") if isinstance(data.get("database"), dict) else None
    if found is None or _text(found.get("engine")) is None:
        return None
    return {"engine": _text(found.get("engine")), "server_version": _text(found.get("server_version"))}


@bp.get("/posture/overview")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def overview():
    now = clock.now()
    with db.engine().connect() as conn:
        versions = reading.current(conn)
        reads = reading.read(conn, _in_view(conn), now, versions)
        lines = queue.lines(conn, reads, now)
        current, _ = _current(conn, versions)
    expiries = expiry.lines(reads, now)
    counted = [n for n in (reading.active_cas(r) for r in reads) if n is not None]
    return ok({
        "dimensions": list(FLEET_DIMENSIONS),
        "tiles": {"instances": len(reads), "by_worst": _tally(r.posture["worst"] for r in reads),
                  "by_dimension": {d: _tally(r.posture["dimensions"][d]["verdict"] for r in reads)
                                   for d in FLEET_DIMENSIONS},
                  "queue_actions": sum(1 for line in lines if line["verdict"] == ACTION),
                  "queue_watches": sum(1 for line in lines if line["verdict"] == WATCH),
                  # active CAs of the fresh answers, and how many instances gave one: the unread are never zero
                  "authorities": {"active": sum(counted), "read": len(counted)}},
        "queue": lines,
        "matrix": [{"instance_id": r.id, "name": r.name, "labels": list(r.labels), "worst": r.posture["worst"],
                    "dimensions": _dimensions(r)} for r in reads],
        "horizon": [{"days": days, "entries": sum(1 for e in expiries if expiry.within(e, now, days))}
                    for days in EXPIRY_HORIZONS],
        "versions": {"current": current, **_distribution(reads, current)},
    })


@bp.get("/posture/instances/<int:instance_id>")
@policy(action="fleet.read", role="fleet_viewer", scope="instance")
def instance_posture(instance_id):
    now = clock.now()
    with db.engine().connect() as conn:
        versions = reading.current(conn)
        found = reading.read(conn, [instance_id], now, versions)
        if not found:
            return error("not_found", "Not found.", 404)
        r = found[0]
        lines = queue.lines(conn, found, now)
        current, _ = _current(conn, versions)
    return ok({"instance_id": r.id, "name": r.name, "labels": list(r.labels), "state": r.state["state"],
               "fresh": r.state["fresh"], "worst": r.posture["worst"], "dimensions": _dimensions(r, fleet=False),
               "causes": [{k: v for k, v in line.items() if k not in ("instance_id", "name")} for line in lines],
               "objective": {"backup_max_age_hours": r.objective["hours"], "label": r.objective["label"]},
               "current_versions": current})


@bp.get("/posture/expiry")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def expiries():
    raw = request.args.get("horizon")
    try:
        horizon = DEFAULT_HORIZON if raw is None else int(raw)
    except ValueError:
        horizon = None
    if horizon not in EXPIRY_HORIZONS:
        return error("invalid_horizon", "horizon is one of " + ", ".join(map(str, EXPIRY_HORIZONS)) + ".", 400)
    now = clock.now()
    with db.engine().connect() as conn:
        reads = reading.read(conn, _in_view(conn), now)
    return ok({"horizon": horizon, "expiries": expiry.lines(reads, now, horizon)})


@bp.get("/posture/backups")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def backups():
    now = clock.now()
    with db.engine().connect() as conn:
        reads = reading.read(conn, _in_view(conn), now)
    rows = []
    for r in reads:
        judged = r.posture["dimensions"]["backup"]
        data = r.state.get("data") if r.state.get("fresh") and isinstance(r.state.get("data"), dict) else {}
        block = data.get("backup") if isinstance(data.get("backup"), dict) else {}
        rows.append({"instance_id": r.id, "name": r.name, "url": r.url, "verdict": judged["verdict"], "code": judged["code"],
                     "params": judged["params"], "scheduled": block.get("scheduled"),
                     "last_archive_at": block.get("last_archive_at"), "last_outcome": block.get("last_outcome"),
                     "objective": {"backup_max_age_hours": r.objective["hours"], "label": r.objective["label"]}})
    by_code = {}
    for row in rows:
        by_code[row["code"]] = by_code.get(row["code"], 0) + 1
    return ok({"backups": rows, "by_verdict": _tally(row["verdict"] for row in rows), "by_code": by_code})


@bp.get("/posture/versions")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def versions_view():
    now = clock.now()
    with db.engine().connect() as conn:
        versions = reading.current(conn)
        reads = reading.read(conn, _in_view(conn), now, versions)
        current, flagged = _current(conn, versions)
    in_view = {r.id for r in reads}
    rows = []
    for r in reads:
        judged = r.posture["dimensions"]["version"]
        # every column is of the last poll, as the version: a kept answer would sit beside a "not read" version
        data = r.state.get("data") if r.state.get("fresh") is True and isinstance(r.state.get("data"), dict) else {}
        rows.append({"instance_id": r.id, "name": r.name, "url": r.url, "version": _version(r),
                     "channel": data.get("update_channel"), "verdict": judged["verdict"], "code": judged["code"],
                     "params": judged["params"], "package": _package(data), "database": _database(data)})
    return ok({"current": current, "flagged": [f for f in flagged if f["instance_id"] in in_view],
               "versions": rows, **_distribution(reads, current)})


# --- objectives --------------------------------------------------------------------------------------------

@bp.get("/objectives")
@policy(action="fleet.read", role="fleet_viewer", scope="fleet")
def read_objectives():
    with db.engine().connect() as conn:
        table = objectives.read(conn)
        admin = getattr(g.operator, "role", None) == "console_admin"
        scope = request.args.get("scope")
        if admin and not (scope and scope.strip()):
            return ok(table)
        # a label no instance in view carries is not shown outside the whole fleet, as GET /labels
        ids = _in_view(conn)
        carried = {label for labels in store.labels_of(conn, ids).values() for label in labels}
    return ok({"default_hours": table["default_hours"],
               "objectives": [o for o in table["objectives"] if o["label"] in carried]})


@bp.post("/objectives/preview")
@policy(action="objectives.update", role="console_admin")
def preview_objectives():
    """The instances whose backup verdict a PUT of this body would change; nothing is written."""
    try:
        wanted = objectives.parse(request.get_json(silent=True))
    except (objectives.ObjectiveError, LabelError) as exc:
        return error(exc.code, exc.message, 400)
    now = clock.now()
    with db.engine().connect() as conn:
        ids = instances_in_view(g.operator, None, conn)
        versions = reading.current(conn)
        before = reading.read(conn, ids, now, versions)
        after = {r.id: r for r in reading.read(conn, ids, now, versions, table=wanted)}
    changed = []
    for r in before:
        was, will = r.posture["dimensions"]["backup"]["verdict"], after[r.id].posture["dimensions"]["backup"]["verdict"]
        if was != will:
            changed.append({"instance_id": r.id, "name": r.name, "before": was, "after": will})
    return ok({"count": len(changed), "instances": changed})


@bp.put("/objectives")
@policy(action="objectives.update", role="console_admin", fresh_code=True)
def update_objectives():
    body = request.get_json(silent=True)
    try:
        wanted = objectives.parse(body)
    except (objectives.ObjectiveError, LabelError) as exc:
        audit_sink.record("objectives_changed", "refused", details={"reason": exc.code})
        return error(exc.code, exc.message, 400)
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        # wholly before or after a label rename, which carries the objectives' labels along
        label_store.hold_against_rename(conn)
        objectives.hold_against_writers(conn)
        before = objectives.read(conn)
        objectives.write(conn, wanted, clock.now())
        after = objectives.read(conn)
        # no entry, no change: the entry joins the transaction
        audit_sink.record("objectives_changed", "ok", details={"before": before, "after": after}, conn=conn)
    return ok(after)
