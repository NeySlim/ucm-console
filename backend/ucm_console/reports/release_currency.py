"""Release currency: the days of the period each instance spent on the current version and behind it.

A day whose last poll was not read counts as not read: it is never current (so never "in order") and never behind."""
from . import series
from .model import Report, Section


def flag(mine, day):
    """1 current, 0 behind, None not read, "none" without a measure."""
    return mine[day]["on_current_version"] if day in mine else "none"


def _behind_since(days, mine):
    """The first day of the unbroken run of behind days that ends at the latest measured day, else None."""
    since = None
    for day in days:
        if mine and day > max(mine):
            break
        row = mine.get(day)
        since = (since or day) if row is not None and row["on_current_version"] == 0 else None
    return since


def build(ctx):
    t = ctx.t
    days = ctx.period.days()
    ids = [i["id"] for i in ctx.instances]
    found = series.read(ctx.conn, ids, days[0], days[-1])
    rows = []
    for inst in ctx.instances:
        mine = found[inst["id"]]
        flags = [flag(mine, d) for d in days]
        version = next((mine[d]["version"] for d in reversed(days) if d in mine and mine[d]["version"]), None)
        rows.append([inst["name"], version, flags.count(1), flags.count(0), flags.count(None), flags.count("none"),
                     _behind_since(days, mine)])
    return Report(
        "release_currency", t("report.release_currency.title"), t("report.release_currency.description"),
        ctx.header(),
        [Section("currency", t("section.currency"),
                 [t("column.instance"), t("column.version"), t("column.days_current"), t("column.days_behind"),
                  t("column.days_unread"), t("column.days_no_measure"), t("column.behind_since")], rows,
                 t("note.currency"))], ctx.lang)
