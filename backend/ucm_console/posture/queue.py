"""The queue "To handle": one line per cause (instance, nature); causes keep their opening date while they last."""
import datetime
import json

from sqlalchemy import bindparam, text

from .rules import SEVERITY, UNREAD


def _iso(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.UTC).isoformat(timespec="seconds") if epoch else None


def read_dimensions(posture):
    """The dimensions wholly read by an evaluation: none of their findings is unread."""
    return {d for d, v in posture["dimensions"].items() if all(f["verdict"] != UNREAD for f in v["findings"])}


def sync(conn, instance_id, posture, now):
    """Record the causes of one evaluation: open the new ones, refresh those that last, close those gone.

    A dimension not wholly read (one finding unread) closes nothing: what it said last is not known to be over."""
    present = {(c["dimension"], c["nature"]): c for c in posture["causes"]}
    for (dimension, nature), cause in present.items():
        conn.execute(text(
            "INSERT INTO causes (instance_id, dimension, nature, verdict, params, opened_at, last_seen_at) "
            "VALUES (:i, :d, :n, :v, :p, :now, :now) "
            "ON CONFLICT (instance_id, dimension, nature) WHERE closed_at IS NULL "
            "DO UPDATE SET verdict = excluded.verdict, params = excluded.params, last_seen_at = excluded.last_seen_at"),
            {"i": instance_id, "d": dimension, "n": nature, "v": cause["verdict"],
             "p": json.dumps(cause["params"], separators=(",", ":")), "now": now})
    read = sorted(read_dimensions(posture))
    if not read:
        return
    still = conn.execute(text(
        "SELECT id, dimension, nature FROM causes WHERE instance_id = :i AND closed_at IS NULL AND dimension IN :d")
        .bindparams(bindparam("d", expanding=True)), {"i": instance_id, "d": read}).all()
    gone = [ident for ident, dimension, nature in still if (dimension, nature) not in present]
    if gone:
        conn.execute(text("UPDATE causes SET closed_at = :now WHERE id IN :ids")
                     .bindparams(bindparam("ids", expanding=True)), {"now": now, "ids": gone})


def opened(conn, ids):
    """{(instance id, dimension, nature): opened_at} of the open causes of these instances."""
    if not ids:
        return {}
    found = conn.execute(text(
        "SELECT instance_id, dimension, nature, opened_at FROM causes WHERE closed_at IS NULL AND instance_id IN :ids")
        .bindparams(bindparam("ids", expanding=True)), {"ids": list(ids)})
    return {(i, d, n): at for i, d, n, at in found}


def lines(conn, reads, now):
    """The queue of these instances (posture.reading.Read): actions first, then watches, then the oldest."""
    since = opened(conn, [r.id for r in reads])
    out = []
    for r in reads:
        for cause in r.posture["causes"]:
            at = since.get((r.id, cause["dimension"], cause["nature"]))
            out.append({"instance_id": r.id, "name": r.name, "dimension": cause["dimension"],
                        "nature": cause["nature"], "verdict": cause["verdict"], "params": cause["params"],
                        "since": _iso(at), "_at": at if at is not None else now})
    out.sort(key=lambda line: (-SEVERITY[line["verdict"]], line["_at"], line["name"], line["instance_id"],
                               line["dimension"], line["nature"]))
    for line in out:
        del line["_at"]
    return out
