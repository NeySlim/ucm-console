"""Backup evidence: the age of the newest archive against the objective, day by day; a day without a measure says so."""
from ..posture import objectives
from . import series
from .model import Report, Section

IN, OUT, UNREAD, NONE = "in_objective", "outside_objective", "unread", "no_measure"


def _status(row):
    if row is None:
        return NONE
    flag = row["backup_in_objective"]
    return UNREAD if flag is None else (IN if flag else OUT)


def _applied(ctx, table):
    """The objectives that apply to the instances of the scope, as text: the default and the labels they carry."""
    t = ctx.t
    carried = {label for inst in ctx.instances for label in inst["labels"]}
    parts = [t("objective.default", hours=table["default_hours"])]
    parts += [t("objective.label", label=o["label"], hours=o["backup_max_age_hours"])
              for o in table["objectives"] if o["label"] in carried]
    return "; ".join(parts)


def build(ctx):
    t = ctx.t
    table = objectives.read(ctx.conn)
    ids = [i["id"] for i in ctx.instances]
    days = ctx.period.days()
    found = series.read(ctx.conn, ids, days[0], days[-1])
    summary, every, outside = [], [], []
    for inst in ctx.instances:
        mine = found[inst["id"]]
        applied = objectives.for_labels(table, inst["labels"])["hours"]
        count = dict.fromkeys((IN, OUT, UNREAD, NONE), 0)
        worst = None
        for day in days:
            row = mine.get(day)
            status = _status(row)
            count[status] += 1
            age = row["backup_age_hours"] if row else None
            if age is not None:
                worst = age if worst is None else max(worst, age)
            line = [inst["name"], day, age, row["objective_hours"] if row else None, t(f"status.{status}")]
            every.append(line)
            if status != IN:
                outside.append(line)
        summary.append([inst["name"], applied, worst, count[IN], count[OUT], count[UNREAD], count[NONE]])
    return Report(
        "backup_evidence", t("report.backup_evidence.title"), t("report.backup_evidence.description"),
        ctx.header((t("header.objective"), _applied(ctx, table))),
        [Section("summary", t("section.backup_summary"),
                 [t("column.instance"), t("column.objective_hours"), t("column.worst_age_hours"),
                  t("column.days_in_objective"), t("column.days_outside_objective"), t("column.days_unread"),
                  t("column.days_no_measure")], summary, t("note.backup_summary")),
         Section("days", t("section.backup_days"),
                 [t("column.instance"), t("column.day"), t("column.age_hours"), t("column.objective_hours"),
                  t("column.status")], every, t("note.backup_days"), pdf_rows=outside)], ctx.lang)
