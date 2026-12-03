"""Posture tests: an instance in order, changed one field at a time, judged by the pure engine or written in base."""
import copy
import datetime
import json

from sqlalchemy import text

from ucm_console import db
from ucm_console.instance_client import schema
from ucm_console.posture import engine

from .auth import START

NOW = START
DAY = 86400


def iso(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def data(**changes):
    """The state an instance in order answers at NOW; `changes`: dotted paths ("cas.total") to values."""
    answer = copy.deepcopy(schema.load("system_instance")["response"])
    answer.update(version="3.5", update_channel="stable")
    answer["update"] = {"available": False, "latest_version": None, "checked_at": iso(NOW - 3600)}
    answer["cas"] = {"total": 2, "active": 2, "expired": 0, "expiring_90_days": 0, "expiring_365_days": 0,
                     "next_expiry": iso(NOW + 400 * DAY)}
    answer["backup"] = {"scheduled": True, "last_archive_at": iso(NOW - 3600), "last_outcome": "ok",
                        "last_outcome_at": iso(NOW - 3600)}
    for path, value in changes.items():
        node = answer
        *parents, last = path.split(".")
        for part in parents:
            node = node[part]
        node[last] = value
    return answer


def ha(*nodes):
    """mode of a cluster; each node is (stopped, stale)."""
    return {"ha": True, "node_id": "n0", "nodes": [
        {"node_id": f"n{i}", "leader": i == 0, "stopped": stopped, "stale": stale, "version": "3.5",
         "heartbeat_at": iso(NOW), "package_family": "deb"} for i, (stopped, stale) in enumerate(nodes)]}


def view(state="up", answer=None, fresh=True, **extra):
    return {"state": state, "fresh": fresh, "age_seconds": 10 if fresh else 3600, "since": iso(NOW - DAY),
            "data": data() if answer is None else answer, **extra}


def key(expires_in_days=200, flags=(), generation="recent"):
    return {"expires_at": iso(NOW + expires_in_days * DAY) if expires_in_days is not None else None,
            "flags": [{"code": f} for f in flags], "generation": generation}


def judge(state=None, *, k=None, certificate_days=300, objective_hours=168, current=None, now=NOW,
          legacy_warning=False):
    return engine.evaluate(state or view(), k or key(), NOW + certificate_days * DAY if certificate_days is not None
                           else None, {"hours": objective_hours, "label": None},
                           {"stable": "3.5"} if current is None else current, now, legacy_warning=legacy_warning)


def verdict(posture, dimension):
    found = posture["dimensions"][dimension]
    return found["verdict"], found["code"]


# --- in base ------------------------------------------------------------------------------------------------

def put_state(app, ident, state="up", answer=None, at=NOW, answered=True, certificate_days=300, key_days=200,
              flags=(), generation="recent"):
    """The collector's row of an instance as a poll at `at` left it; its key columns on the instance."""
    answer = data() if answer is None and answered else answer
    values = {"i": ident, "s": state, "since": at - DAY, "poll": at, "answer": at if answered else at - DAY,
              "cert": at + certificate_days * DAY if certificate_days is not None else None,
              "data": json.dumps(answer) if answer is not None else None, "checked": at,
              "flags": json.dumps([{"code": f} for f in flags])}
    with db.engine_of(app).begin() as conn:
        conn.execute(text("DELETE FROM instance_state WHERE instance_id = :i"), {"i": ident})
        conn.execute(text(
            "INSERT INTO instance_state (instance_id, state, cause, since, last_poll_at, last_answer_at, failures, "
            "cert_expires_at, identity, data, key_checked_at, key_flags, revision) VALUES (:i, :s, 'ok', :since, "
            ":poll, :answer, 0, :cert, 'confirmed', :data, :checked, :flags, 0)"), values)
        conn.execute(text("UPDATE instances SET key_expires_at = :k, generation = :g WHERE id = :i"),
                     {"i": ident, "g": generation,
                      "k": iso(at + key_days * DAY) if key_days is not None else None})


def fleet_states(app, per_instance=None):
    """A state in order for each instance of the test fleet (tests.support.fleet), `per_instance` {id: kwargs}."""
    from .fleet import FLEET

    for ident, *_ in FLEET:
        put_state(app, ident, **(per_instance or {}).get(ident, {}))


def scoped_viewer(auth, username, labels, role="fleet_viewer"):
    """A signed-in browser of an operator whose scope is these labels."""
    from ucm_console import rbac

    oid, secret = auth.operator(username, role=role)
    with db.engine_of(auth.app).begin() as conn:
        rbac.write_scope(conn, oid, rbac.Scope("labels", tuple(labels)))
    browser = auth.browser("10.0.0.7")
    auth.sign_in(browser, username, secret)
    return browser


def record(app, ident):
    """What the after_poll callback does for one instance, at the test clock."""
    from ucm_console.posture import hook

    from .alerts import held, outcome

    with app.app_context(), held(app) as lease:
        hook.record_causes({"id": ident, "name": f"instance {ident}"}, "up", outcome(ident, lease))
