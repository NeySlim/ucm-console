"""Expiry forecast: what ends within 12 months of the day of production, soonest first, and how it renews."""
import datetime

from ..posture import expiry, reading
from ..posture.engine import epoch
from ..safe_text import clean
from .context import NAME_LIMIT
from .model import Report, Section

HORIZON_DAYS = 365


def _month(at):
    return datetime.datetime.fromtimestamp(at, datetime.UTC).strftime("%Y-%m")


def _months(now):
    out, year, month = [], *map(int, _month(now).split("-"))
    last = _month(now + HORIZON_DAYS * 86400)
    while True:
        key = f"{year:04d}-{month:02d}"
        out.append(key)
        if key == last:
            return out
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def build(ctx):
    t = ctx.t
    lines = expiry.lines(reading.read(ctx.conn, ctx.ids, ctx.now), ctx.now, HORIZON_DAYS)
    expired = sum(1 for line in lines if line["days"] < 0)
    per_month = dict.fromkeys(_months(ctx.now), 0)
    for line in lines:
        if line["days"] >= 0:
            per_month[_month(epoch(line["expires_at"]))] += 1
    rows = []
    for line in lines:
        basis = ""
        if line["kind"] == "ca":
            basis = t("basis.read" if line.get("fresh") else "basis.last_known")
        rows.append([clean(line["name"], NAME_LIMIT), t(f"expiry.kind.{line['kind']}"), line["expires_at"][:10],
                     line["days"], t(f"renewal.{line['renewal']}"), basis])
    horizon = t("header.horizon_value", first=ctx.produced[:10],
                last=datetime.datetime.fromtimestamp(ctx.now + HORIZON_DAYS * 86400, datetime.UTC).date().isoformat())
    return Report(
        "expiry_forecast", t("report.expiry_forecast.title"), t("report.expiry_forecast.description"),
        ctx.header((t("header.horizon"), horizon)),
        [Section("months", t("section.months"), [t("column.month"), t("column.expiries")],
                 [[t("month.expired"), expired], *([m, n] for m, n in per_month.items())], t("note.months")),
         Section("expiries", t("section.expiries"),
                 [t("column.instance"), t("column.kind"), t("column.expires"), t("column.days_left"),
                  t("column.renewal"), t("column.basis")], rows, t("note.expiries"))], ctx.lang)
