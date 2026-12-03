"""The life of an alert: opened by three concordant reads of a cause (the first, for the link cause of a suspended
instance), closed by three reads without it."""
from sqlalchemy import text

from ..collector import states
from ..history import KEEP_DAYS
from ..posture.rules import LINK

READS = 3


def step(conn, instance_id, now, read, state=None):
    """One interrogation of an instance, read from the causes the posture just recorded.

    Only the dimensions in `read` (wholly read by this poll) count: a cause seen now is present, a tracked one
    not seen is absent. A dimension not wholly read counts neither way, even once its cause is closed.
    A suspended `state` is not polled again until confirmed: its link cause opens at the first read."""
    at_once = state in states.SUSPENDED
    seen = {}
    for dimension, nature, verdict in conn.execute(text(
            "SELECT dimension, nature, verdict FROM causes "
            "WHERE instance_id = :i AND closed_at IS NULL AND last_seen_at = :now"), {"i": instance_id, "now": now}):
        if dimension in read:
            seen[(dimension, nature)] = verdict
    tracked = {(d, n): (p, a) for d, n, p, a in conn.execute(text(
        "SELECT dimension, nature, present_reads, absent_reads FROM alert_reads WHERE instance_id = :i"),
        {"i": instance_id})}
    live = {(d, n): (ident, severity) for ident, d, n, severity in conn.execute(text(
        "SELECT id, dimension, nature, severity FROM alerts WHERE instance_id = :i AND state <> 'closed'"),
        {"i": instance_id})}
    key = {"i": instance_id}
    for (dimension, nature), verdict in seen.items():
        present = tracked.get((dimension, nature), (0, 0))[0] + 1
        _track(conn, instance_id, dimension, nature, present, 0, (dimension, nature) in tracked)
        if (dimension, nature) in live:
            ident, severity = live[(dimension, nature)]
            if severity != verdict:
                conn.execute(text("UPDATE alerts SET severity = :s, severity_changed_at = :now WHERE id = :id"),
                             {"s": verdict, "now": now, "id": ident})
        elif present >= READS or (at_once and dimension == LINK):
            conn.execute(text(
                "INSERT INTO alerts (instance_id, dimension, nature, severity, severity_changed_at, state, "
                "opened_at, concordant_reads) VALUES (:i, :d, :n, :s, :now, 'open', :now, :r)"),
                {**key, "d": dimension, "n": nature, "s": verdict, "now": now, "r": present})
    for (dimension, nature), (_, absent) in tracked.items():
        if (dimension, nature) in seen or dimension not in read:
            continue
        absent += 1
        if (dimension, nature) in live and absent >= READS:
            conn.execute(text("UPDATE alerts SET state = 'closed', closed_at = :now, concordant_reads = :r "
                              "WHERE id = :id"), {"now": now, "r": absent, "id": live[(dimension, nature)][0]})
        if (dimension, nature) in live and absent < READS:
            _track(conn, instance_id, dimension, nature, 0, absent, True)
        else:
            conn.execute(text("DELETE FROM alert_reads WHERE instance_id = :i AND dimension = :d AND nature = :n"),
                         {**key, "d": dimension, "n": nature})


def _track(conn, instance_id, dimension, nature, present, absent, exists):
    values = {"i": instance_id, "d": dimension, "n": nature, "p": present, "a": absent}
    if exists:
        conn.execute(text("UPDATE alert_reads SET present_reads = :p, absent_reads = :a "
                          "WHERE instance_id = :i AND dimension = :d AND nature = :n"), values)
    else:
        conn.execute(text("INSERT INTO alert_reads (instance_id, dimension, nature, present_reads, absent_reads) "
                          "VALUES (:i, :d, :n, :p, :a)"), values)


def purge(conn, now):
    """Closed alerts older than the history kept; the count removed."""
    return conn.execute(text("DELETE FROM alerts WHERE state = 'closed' AND closed_at < :limit"),
                        {"limit": int(now - KEEP_DAYS * 86400)}).rowcount
