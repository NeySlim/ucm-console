"""Console activity: who did what, counted, over the period, with the audit chain verified at production.

Counts only: no entry, address or detail of the log is copied into a report."""
import datetime

from sqlalchemy import case, func, select, text

from .. import db
from ..audit import chain
from ..audit.model import audit_log
from ..safe_text import clean
from .context import NAME_LIMIT
from .model import Report, Section


def _bounds(period):
    first = period.first.strftime("%Y-%m-%dT00:00:00.000Z")
    after = (period.last + datetime.timedelta(days=1)).strftime("%Y-%m-%dT00:00:00.000Z")
    return first, after


def _operators(conn):
    return {str(i): n for i, n in conn.execute(text("SELECT id, username FROM operators"))}


def _chain_text(verdict, t):
    if verdict.valid:
        return t("chain.valid", count=verdict.count)
    return t("chain.invalid", rank=verdict.first_bad_rank, reason=t(f"chain.reason.{verdict.reason}"))


def build(ctx):
    t = ctx.t
    verdict = chain.verify_database(db.engine())
    first, after = _bounds(ctx.period)
    c = audit_log.c
    where = [c.occurred_at >= first, c.occurred_at < after]
    if ctx.label:
        where.append(c.instance_id.in_([str(i) for i in ctx.ids]))
    by_action = ctx.conn.execute(
        select(c.action, c.result, func.count(), func.min(c.occurred_at), func.max(c.occurred_at))
        .where(*where).group_by(c.action, c.result).order_by(c.action, c.result)).all()
    by_actor = ctx.conn.execute(
        select(c.actor, c.role, func.count(), func.sum(case((c.result != "ok", 1), else_=0)))
        .where(*where).group_by(c.actor, c.role).order_by(func.count().desc(), c.actor)).all()
    names = _operators(ctx.conn)
    actions = [[clean(a, 64), t(f"result.{r}"), n, lo[:16].replace("T", " "), hi[:16].replace("T", " ")]
               for a, r, n, lo, hi in by_action]
    actors = [[clean(names.get(a, a), NAME_LIMIT), clean(role or "", 40), n, int(bad or 0)]
              for a, role, n, bad in by_actor]
    return Report(
        "console_activity", t("report.console_activity.title"), t("report.console_activity.description"),
        ctx.header((t("header.chain"), _chain_text(verdict, t)),
                   (t("header.chain_rank"), verdict.count)),
        [Section("operators", t("section.operators"),
                 [t("column.operator"), t("column.role"), t("column.entries"), t("column.not_ok")], actors,
                 t("note.operators")),
         Section("actions", t("section.actions"),
                 [t("column.action"), t("column.result"), t("column.entries"), t("column.first"), t("column.last")],
                 actions, t("note.actions"))], ctx.lang)
