"""Fleet posture: the verdict of each dimension for each instance at the end of the period, and what changed."""
from ..aggregates.daily import COLUMNS
from ..posture import expiry, reading
from ..posture.rules import FLEET_DIMENSIONS, SEVERITY
from ..safe_text import clean
from . import backup_evidence, release_currency, series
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


def _measured(available, unavailable):
    """A share over a measured time that rounds to 0 instance-days (under a tenth) is not a figure of the month."""
    return (available + unavailable) * 10 >= 86400


def _availability(available, unavailable, t):
    if not _measured(available, unavailable):
        return t("status.not_measured")
    return t("availability.value", value=_share(available, unavailable))


def _instance_days(seconds, t):
    """Measured time in instance-days, rounded down to a tenth."""
    tenths = seconds * 10 // 86400
    return str(tenths // 10) if tenths % 10 == 0 else f"{tenths // 10}{t('number.decimal')}{tenths % 10}"


def _coverage(available, unavailable, days, t):
    if not _measured(available, unavailable):
        return t("status.not_measured")
    return t("availability.coverage", value=_share(available, unavailable),
             measured=_instance_days(available + unavailable, t), days=days)


def _day_share(statuses, good, unread, none, t):
    """Instance-days in `good` out of all of the period, as backup evidence and release currency count them;
    days not read and days without a measure are said apart, never counted good."""
    if not statuses:
        return t("status.not_measured")
    part, whole = statuses.count(good), len(statuses)
    return t("instance_days.share", part=part, days=whole, value=part * 100 // whole,
             unread=t("instance_days.unread", count=statuses.count(unread)),
             none=t("instance_days.no_measure", count=statuses.count(none)))


def _authorities(reads, ctx):
    """Active CAs summed over the instances read; those not read are counted apart, never as zero."""
    counts = [n for n in (reading.active_cas(r) for r in reads) if n is not None]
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
    days = ctx.period.days()
    backups = [backup_evidence.status_of(now[i].get(d)) for i in ids for d in days]
    releases = [release_currency.flag(now[i], d) for i in ids for d in days]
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
                   (t("header.authorities"), _authorities(reads, ctx)), (t("header.nearest"), _nearest(reads, ctx)),
                   (t("header.backup_in_objective"),
                    _day_share(backups, backup_evidence.IN, backup_evidence.UNREAD, backup_evidence.NONE, t)),
                   (t("header.current_release"), _day_share(releases, 1, None, "none", t))),
        [Section("posture", t("section.posture"),
                 [t("column.instance"), t("column.address"), t("column.labels"), t("column.days_measured"),
                  *names.values(), t("column.availability_period")], rows,
                 f"{t('note.posture')} {t('note.availability')}"),
         Section("changes", t("section.changes", previous=since),
                 [t("column.instance"), t("column.dimension"), t("column.was"), t("column.is"),
                  t("column.direction")], changes, t("note.changes"))], ctx.lang)
