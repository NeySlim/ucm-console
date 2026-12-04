"""Fleet posture: the verdict of each dimension for each instance at the end of the period, and what changed."""
from ..aggregates.daily import COLUMNS
from ..posture import expiry, reading
from ..posture.rules import FLEET_DIMENSIONS, SEVERITY
from ..safe_text import clean
from . import series
from .context import NAME_LIMIT
from .model import Report, Section


def _verdict(row, dimension, t):
    value = row[COLUMNS[dimension]] if row else None
    return t(f"verdict.{value}") if value else t("status.no_measure")


def _seconds(days):
    """(available, unavailable) seconds over the measured days of one instance."""
    return (sum(r["available_seconds"] for r in days.values()), sum(r["unavailable_seconds"] for r in days.values()))


def _share(available, unavailable):
    """Rounded down: 100 only when the instance was never found unavailable; None when nothing was measured."""
    measured = available + unavailable
    return available * 100 // measured if measured else None


def _availability(available, unavailable, t):
    share = _share(available, unavailable)
    return t("status.not_measured") if share is None else t("availability.value", value=share)


def _instance_days(seconds, t):
    """Measured time in instance-days, rounded down to a tenth."""
    tenths = seconds * 10 // 86400
    return str(tenths // 10) if tenths % 10 == 0 else f"{tenths // 10}{t('number.decimal')}{tenths % 10}"


def _coverage(available, unavailable, days, t):
    if _share(available, unavailable) is None:
        return t("status.not_measured")
    return t("availability.coverage", value=_share(available, unavailable),
             measured=_instance_days(available + unavailable, t), days=days)


def _active(read):
    """The active CAs an instance gave at the last poll; None when that poll gave no count."""
    # an answer kept by a down or refused instance is not a reading of the last poll
    fresh = read.state.get("fresh") is True and isinstance(read.state.get("data"), dict)
    data = read.state["data"] if fresh else {}
    cas = data.get("cas") if isinstance(data.get("cas"), dict) else {}
    active = cas.get("active")
    return active if isinstance(active, int) and not isinstance(active, bool) and active >= 0 else None


def _authorities(reads, ctx):
    """Active CAs summed over the instances read; those not read are counted apart, never as zero."""
    counts = [n for n in (_active(r) for r in reads) if n is not None]
    return ctx.t("authorities.value", count=sum(counts), read=len(counts), instances=len(ctx.ids))


def _nearest(reads, ctx):
    """The nearest end of an active CA read at the last poll, as Expiry forecast dates it, and its instance."""
    line = next((line for line in expiry.lines(reads, ctx.now) if line["kind"] == "ca" and line["fresh"]), None)
    if line is None:
        return ctx.t("status.no_authority")
    return ctx.t("nearest.value", date=line["expires_at"][:10], instance=clean(line["name"], NAME_LIMIT))


def _direction(before, after, t):
    return t("change.worse" if SEVERITY[after] > SEVERITY[before] else "change.better")


def build(ctx):
    t = ctx.t
    # what the instances gave at their last poll before production, not at the end of the period
    reads = reading.read(ctx.conn, ctx.ids, ctx.now)
    previous = ctx.period.previous()
    ids = [i["id"] for i in ctx.instances]
    now = series.read(ctx.conn, ids, ctx.period.first.isoformat(), ctx.period.last.isoformat())
    before = series.read(ctx.conn, ids, previous.first.isoformat(), previous.last.isoformat())
    names = {d: t(f"dimension.{d}") for d in FLEET_DIMENSIONS}
    rows, changes, fleet = [], [], [0, 0]
    for inst in ctx.instances:
        current, older = series.last_day(now[inst["id"]]), series.last_day(before[inst["id"]])
        available, unavailable = _seconds(now[inst["id"]])
        fleet[0] += available
        fleet[1] += unavailable
        # the availability over the period comes after the columns the interface reads by position
        rows.append([inst["name"], inst["url"], ", ".join(inst["labels"]), len(now[inst["id"]]),
                     *(_verdict(current, d, t) for d in FLEET_DIMENSIONS), _availability(available, unavailable, t)])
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
        "fleet_posture", t("report.fleet_posture.title"), t("report.fleet_posture.description"),
        ctx.header((t("header.availability"), _coverage(*fleet, len(ctx.ids) * len(ctx.period.days()), t)),
                   (t("header.authorities"), _authorities(reads, ctx)), (t("header.nearest"), _nearest(reads, ctx))),
        [Section("posture", t("section.posture"),
                 [t("column.instance"), t("column.address"), t("column.labels"), t("column.days_measured"),
                  *names.values(), t("column.availability_period")], rows,
                 f"{t('note.posture')} {t('note.availability')}"),
         Section("changes", t("section.changes", previous=since),
                 [t("column.instance"), t("column.dimension"), t("column.was"), t("column.is"),
                  t("column.direction")], changes, t("note.changes"))], ctx.lang)
