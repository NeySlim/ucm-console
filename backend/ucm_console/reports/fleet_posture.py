"""Fleet posture: the verdict of each dimension for each instance at the end of the period, and what changed."""
from ..aggregates.daily import COLUMNS
from ..posture.rules import FLEET_DIMENSIONS, SEVERITY
from . import series
from .model import Report, Section


def _verdict(row, dimension, t):
    value = row[COLUMNS[dimension]] if row else None
    return t(f"verdict.{value}") if value else t("status.no_measure")


def _direction(before, after, t):
    return t("change.worse" if SEVERITY[after] > SEVERITY[before] else "change.better")


def build(ctx):
    t = ctx.t
    previous = ctx.period.previous()
    ids = [i["id"] for i in ctx.instances]
    now = series.read(ctx.conn, ids, ctx.period.first.isoformat(), ctx.period.last.isoformat())
    before = series.read(ctx.conn, ids, previous.first.isoformat(), previous.last.isoformat())
    names = {d: t(f"dimension.{d}") for d in FLEET_DIMENSIONS}
    rows, changes = [], []
    for inst in ctx.instances:
        current, older = series.last_day(now[inst["id"]]), series.last_day(before[inst["id"]])
        rows.append([inst["name"], inst["url"], ", ".join(inst["labels"]), len(now[inst["id"]]),
                     *(_verdict(current, d, t) for d in FLEET_DIMENSIONS)])
        if current is None or older is None:
            continue
        for d in FLEET_DIMENSIONS:
            was, is_ = older[COLUMNS[d]], current[COLUMNS[d]]
            if was and is_ and was != is_:
                changes.append([inst["name"], names[d], t(f"verdict.{was}"), t(f"verdict.{is_}"),
                                _direction(was, is_, t)])
    # the month is written in words, as the period selector names it
    since = t("section.changes_month", month=t(f"month_name.{previous.first:%m}"), year=previous.first.year)
    return Report(
        "fleet_posture", t("report.fleet_posture.title"), t("report.fleet_posture.description"), ctx.header(),
        [Section("posture", t("section.posture"),
                 [t("column.instance"), t("column.address"), t("column.labels"), t("column.days_measured"),
                  *names.values()], rows, t("note.posture")),
         Section("changes", t("section.changes", previous=since),
                 [t("column.instance"), t("column.dimension"), t("column.was"), t("column.is"),
                  t("column.direction")], changes, t("note.changes"))], ctx.lang)
