"""What the engine reads, gathered from the base: the collector's state, the key, objectives, current versions."""
import json
from dataclasses import dataclass

from sqlalchemy import bindparam, text

from .. import settings
from ..collector.poll import STATE_COLUMNS
from ..collector.routes import state_view
from ..collector.scheduler import PERIOD
from ..inventory import store
from . import engine, objectives, release
from .rules import LEGACY_WARNING


@dataclass(frozen=True)
class Read:
    """One instance as the posture sees it."""
    id: int
    name: str
    labels: tuple
    state: dict
    key: dict
    certificate: int | None
    objective: dict
    posture: dict
    # the version the inventory keeps: the last answer's, or the enrolment's when none came since
    known_version: str | None = None
    url: str | None = None


def active_cas(read):
    """The active CAs an instance gave at the last poll; None when that poll gave no count."""
    # an answer kept by a down or refused instance is not a reading of the last poll
    fresh = read.state.get("fresh") is True and isinstance(read.state.get("data"), dict)
    data = read.state["data"] if fresh else {}
    cas = data.get("cas") if isinstance(data.get("cas"), dict) else {}
    active = cas.get("active")
    return active if isinstance(active, int) and not isinstance(active, bool) and active >= 0 else None


def _states(conn, ids):
    if not ids:
        return {}
    found = conn.execute(text(f"SELECT {', '.join(STATE_COLUMNS)} FROM instance_state WHERE instance_id IN :ids")
                         .bindparams(bindparam("ids", expanding=True)), {"ids": list(ids)}).mappings().all()
    return {r["instance_id"]: dict(r) for r in found}


def fleet_answers(conn):
    """(id, last data) of every instance of the fleet: the current version is computed on all of them."""
    out = []
    for ident, data in conn.execute(text("SELECT instance_id, data FROM instance_state WHERE data IS NOT NULL")):
        try:
            out.append((ident, json.loads(data)))
        except ValueError:
            continue
    return out


def current(conn):
    """({channel: {"version", "source", "instance_id"}}, flagged) over the whole fleet."""
    return release.current_versions(fleet_answers(conn))


def read(conn, ids, now, versions=None, table=None):
    """[Read] of the instances `ids` that exist, sorted by name then id; `versions`: the result of current();
    `table`: objectives to judge with instead of the stored ones (a preview)."""
    versions = versions if versions is not None else current(conn)
    by_channel = {channel: v["version"] for channel, v in versions[0].items()}
    period = settings.get(PERIOD, conn)
    legacy_warning = settings.get(LEGACY_WARNING, conn)
    table = table if table is not None else objectives.read(conn)
    rows = store.rows(conn, ids)
    tags = store.labels_of(conn, [r["id"] for r in rows])
    held = _states(conn, [r["id"] for r in rows])
    out = []
    for r in rows:
        current_state = held.get(r["id"])
        view = state_view(r["id"], r, current_state, now, period)
        key = {"expires_at": r["key_expires_at"], "generation": r["generation"], "flags": view["key"]["flags"],
               "checked_at": view["key"]["checked_at"]}
        certificate = current_state["cert_expires_at"] if current_state else None
        labels = tuple(tags.get(r["id"], ()))
        objective = objectives.for_labels(table, labels)
        posture = engine.evaluate(view, key, certificate, objective, by_channel, now, legacy_warning=legacy_warning)
        out.append(Read(r["id"], r["name"], labels, view, key, certificate, objective, posture, r["version"], r["url"]))
    return out
