"""After each written poll, the instance's counters and figures of the UTC day are merged into its one row."""
import datetime

from sqlalchemy import text

from .. import db, settings
from ..collector import hooks, states
from ..collector.poll import KEY_UNSEALABLE
from ..collector.scheduler import BACKOFF_CAP, PERIOD
from ..posture import hook as posture_hook
from ..posture import reading
from ..posture.rules import BACKUP, DIMENSIONS, OK, SEVERITY, UNREAD, VERSION

# the column of each dimension's verdict
COLUMNS = {d: ("version_verdict" if d == VERSION else d) for d in DIMENSIONS}
FIGURES = ("version", "on_current_version", "backup_age_hours", "backup_in_objective", "objective_hours")
# the time since the previous poll, given to the class of this one; at most twice the longest wait between two
# polls (the backoff cap, or a longer period): beyond it the console was not asking
TIMES = ("available_seconds", "unavailable_seconds", "unread_seconds")
VALUES = ("polls", "answers", "last_poll_at", *FIGURES, *COLUMNS.values(), *TIMES)
# the classes of the posture's availability: an answer in order, no usable answer or safe mode, nothing judged
AVAILABLE_STATES = frozenset({states.UP, states.DEGRADED, states.MAINTENANCE})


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


def max_gap(conn):
    return 2 * max(settings.get(PERIOD, conn), BACKOFF_CAP)


def time_class(outcome):
    """The column a poll's time goes to: a refusal, a broken trust or an unread answer is neither up nor down."""
    if outcome.connection_failed or outcome.state == states.SAFE_MODE:
        return "unavailable_seconds"
    if outcome.answered and outcome.state in AVAILABLE_STATES:
        return "available_seconds"
    return "unread_seconds"


def _merge(old, polled_at, answered, figures, verdicts, timed=None):
    """The row after one more poll: counts added, the end-of-day figures replaced, the worst verdicts kept."""
    row = {"polls": (old["polls"] if old else 0) + 1, "answers": (old["answers"] if old else 0) + int(answered),
           "last_poll_at": polled_at}
    row.update({c: (old[c] if old else 0) + (timed[1] if timed and timed[0] == c else 0) for c in TIMES})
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
    now = polled = outcome.polled_at
    ident = instance["id"]
    with db.engine().connect().execution_options(sqlite_immediate=True) as conn, conn.begin():
        outcome.guard(conn)
        day = day_of(polled)
        old = conn.execute(text("SELECT * FROM daily_aggregates WHERE instance_id = :i AND day = :d"),
                           {"i": ident, "d": day}).mappings().first()
        # the same poll again, or an older one: already counted
        if old is not None and old["last_poll_at"] >= polled:
            return
        found = reading.read(conn, [ident], now, posture_hook.current_versions(conn, now))
        if not found:
            return
        before = conn.execute(text("SELECT MAX(last_poll_at) FROM daily_aggregates WHERE instance_id = :i "
                                   "AND last_poll_at < :p"), {"i": ident, "p": polled}).scalar()
        # the first poll of an instance measures nothing; the whole gap goes to this poll's day
        timed = (time_class(outcome), min(polled - before, max_gap(conn))) if before else None
        posture = found[0].posture["dimensions"]
        row = _merge(old, polled, outcome.answered, _figures(found[0]), {d: posture[d]["verdict"] for d in DIMENSIONS},
                     timed)
        names = list(VALUES)
        conn.execute(text(
            f"INSERT INTO daily_aggregates (instance_id, day, {', '.join(names)}) "
            f"VALUES (:instance_id, :day, {', '.join(':' + n for n in names)}) "
            f"ON CONFLICT (instance_id, day) DO UPDATE SET {', '.join(f'{n} = excluded.{n}' for n in names)} "
            "WHERE daily_aggregates.last_poll_at < excluded.last_poll_at"),
            {**row, "instance_id": ident, "day": day})
