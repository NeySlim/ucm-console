"""The life of an alert: opened by three concordant reads of a cause, closed by three reads without it."""
from sqlalchemy import text

READS = 3
RETENTION_DAYS = 395  # 13 months of closed alerts


def step(conn, instance_id, now):
    """One interrogation of an instance, read from the causes the posture just recorded.

    A cause seen now is present; an open cause not seen now belongs to a dimension not wholly read (it says
    nothing); a cause neither seen nor open is gone."""
    seen, unknown = {}, set()
    for dimension, nature, verdict, last in conn.execute(text(
            "SELECT dimension, nature, verdict, last_seen_at FROM causes "
            "WHERE instance_id = :i AND closed_at IS NULL"), {"i": instance_id}):
        if last == now:
            seen[(dimension, nature)] = verdict
        else:
            unknown.add((dimension, nature))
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
        elif present >= READS:
            conn.execute(text(
                "INSERT INTO alerts (instance_id, dimension, nature, severity, severity_changed_at, state, "
                "opened_at, concordant_reads) VALUES (:i, :d, :n, :s, :now, 'open', :now, :r)"),
                {**key, "d": dimension, "n": nature, "s": verdict, "now": now, "r": present})
    for (dimension, nature), (_, absent) in tracked.items():
        if (dimension, nature) in seen or (dimension, nature) in unknown:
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
    """Closed alerts older than the retention; the count removed."""
    return conn.execute(text("DELETE FROM alerts WHERE state = 'closed' AND closed_at < :limit"),
                        {"limit": int(now - RETENTION_DAYS * 86400)}).rowcount
