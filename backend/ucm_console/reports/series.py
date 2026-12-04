"""The daily aggregates of some instances over a range of days, as a day-indexed table per instance."""
from sqlalchemy import bindparam, text

from ..aggregates.daily import COLUMNS, FIGURES, TIMES

NO_MEASURE = None


def read(conn, ids, first, last):
    """{instance id: {day: row}} for the days from `first` to `last` (ISO); a day without a row is absent."""
    out = {i: {} for i in ids}
    if not ids:
        return out
    columns = ["polls", "answers", *FIGURES, *COLUMNS.values(), *TIMES]
    found = conn.execute(text(
        f"SELECT instance_id, day, {', '.join(columns)} FROM daily_aggregates "
        "WHERE instance_id IN :ids AND day >= :a AND day <= :b ORDER BY day").bindparams(
        bindparam("ids", expanding=True)), {"ids": list(ids), "a": first, "b": last}).mappings().all()
    for r in found:
        out[r["instance_id"]][r["day"]] = dict(r)
    return out


def last_day(days):
    """The row of the latest measured day, or None."""
    return days[max(days)] if days else None
