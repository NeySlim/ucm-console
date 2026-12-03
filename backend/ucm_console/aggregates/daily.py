"""After each written poll, the instance's counters and figures of the UTC day are merged into its one row."""
import datetime

from sqlalchemy import text

from .. import db
from ..auth import clock
from ..collector import hooks
from ..collector.poll import KEY_UNSEALABLE
from ..posture import hook as posture_hook
from ..posture import reading
from ..posture.rules import BACKUP, DIMENSIONS, OK, SEVERITY, UNREAD, VERSION

# the column of each dimension's verdict
COLUMNS = {d: ("version_verdict" if d == VERSION else d) for d in DIMENSIONS}
FIGURES = ("version", "on_current_version", "backup_age_hours", "backup_in_objective", "objective_hours")
VALUES = ("polls", "answers", "last_poll_at", *FIGURES, *COLUMNS.values())


def day_of(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.UTC).strftime("%Y-%m-%d")


def _worst(old, new):
    return max((v for v in (old, new) if v), key=SEVERITY.get, default=None)


def _flag(verdict):
    return None if verdict == UNREAD else int(verdict == OK)


def _figures(read):
    dimensions = read.posture["dimensions"]
    figures = {"objective_hours": read.objective["hours"], "version": None, "backup_age_hours": None}
    for finding in dimensions[VERSION]["findings"]:
        running = (finding["params"] or {}).get("version")
        if isinstance(running, str):
            figures["version"] = running[:40]
    for finding in dimensions[BACKUP]["findings"]:
        age = (finding["params"] or {}).get("age_hours")
        if isinstance(age, int) and not isinstance(age, bool):
            figures["backup_age_hours"] = age
    figures["on_current_version"] = _flag(dimensions[VERSION]["verdict"])
    figures["backup_in_objective"] = _flag(dimensions[BACKUP]["verdict"])
    return figures


def _merge(old, polled_at, answered, figures, verdicts):
    """The row after one more poll: counts added, the end-of-day figures replaced, the worst verdicts kept."""
    row = {"polls": (old["polls"] if old else 0) + 1, "answers": (old["answers"] if old else 0) + int(answered),
           "last_poll_at": polled_at}
    row.update(figures)
    # a day outside the objective once stays outside it, and the oldest backup of the day is kept
    kept = [old["backup_in_objective"] if old else None, figures["backup_in_objective"]]
    row["backup_in_objective"] = None if all(v is None for v in kept) else int(all(v for v in kept if v is not None))
    ages = [a for a in (old["backup_age_hours"] if old else None, figures["backup_age_hours"]) if a is not None]
    row["backup_age_hours"] = max(ages) if ages else None
    for dimension, column in COLUMNS.items():
        row[column] = _worst(old[column] if old else None, verdicts[dimension])
    return row


@hooks.after_poll
def record_poll(instance, state, outcome):
    # an instance never asked (its key cannot be unsealed) is not an interrogation
    if not outcome.answered and any(f.get("code") == KEY_UNSEALABLE for f in outcome.key_flags):
        return
    now = clock.now()
    ident = instance["id"]
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        polled = conn.execute(text("SELECT last_poll_at FROM instance_state WHERE instance_id = :i"),
                              {"i": ident}).scalar()
        if polled is None:
            return
        day = day_of(polled)
        old = conn.execute(text("SELECT * FROM daily_aggregates WHERE instance_id = :i AND day = :d"),
                           {"i": ident, "d": day}).mappings().first()
        # the same poll again, or an older one: already counted
        if old is not None and old["last_poll_at"] >= polled:
            return
        found = reading.read(conn, [ident], now, posture_hook.current_versions(conn, now))
        if not found:
            return
        posture = found[0].posture["dimensions"]
        row = _merge(old, polled, outcome.answered, _figures(found[0]), {d: posture[d]["verdict"] for d in DIMENSIONS})
        names = list(VALUES)
        conn.execute(text(
            f"INSERT INTO daily_aggregates (instance_id, day, {', '.join(names)}) "
            f"VALUES (:instance_id, :day, {', '.join(':' + n for n in names)}) "
            f"ON CONFLICT (instance_id, day) DO UPDATE SET {', '.join(f'{n} = excluded.{n}' for n in names)} "
            "WHERE daily_aggregates.last_poll_at < excluded.last_poll_at"),
            {**row, "instance_id": ident, "day": day})
