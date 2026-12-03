"""The collector in tests: enrolled fake instances, a collector on the test clock, and what it wrote."""
import json
import random

from sqlalchemy import text

from ucm_console import db
from ucm_console.collector.scheduler import Collector


def make_collector(app, clock, **options):
    options.setdefault("rng", random.Random(7))
    return Collector(app, clock=clock, **options)


def poll(collector, ident):
    """One poll of `ident` by this collector, the lease taken first."""
    assert collector.lease.acquire()
    return collector.poller(ident, collector.clock, None)


def state(app, ident):
    with db.engine_of(app).connect() as conn:
        found = conn.execute(text("SELECT * FROM instance_state WHERE instance_id = :i"), {"i": ident}).mappings().first()
    if found is None:
        return None
    out = dict(found)
    out["data"] = json.loads(out["data"]) if out["data"] else None
    out["key_flags"] = json.loads(out["key_flags"]) if out["key_flags"] else []
    return out


def transitions(app, ident=None):
    sql = "SELECT instance_id, at, from_state, to_state, cause FROM state_transitions"
    params = {}
    if ident is not None:
        sql += " WHERE instance_id = :i"
        params["i"] = ident
    with db.engine_of(app).connect() as conn:
        return [dict(r) for r in conn.execute(text(sql + " ORDER BY id"), params).mappings()]


def instance(app, ident):
    with db.engine_of(app).connect() as conn:
        return dict(conn.execute(text("SELECT * FROM instances WHERE id = :i"), {"i": ident}).mappings().first())


def state_requests(fake):
    return [r for r in fake.requests() if r[1] == "/api/v2/system/instance"]
