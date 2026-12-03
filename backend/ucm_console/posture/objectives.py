"""Backup objectives: a default and one per label; an instance takes the strictest of its labels'."""
from sqlalchemy import text

from ..inventory import labels as label_store
from ..inventory.labels import LabelError
from .rules import DEFAULT_BACKUP_HOURS, MAX_BACKUP_HOURS

MAX_OBJECTIVES = 200


class ObjectiveError(ValueError):
    def __init__(self, message):
        super().__init__(message)
        self.code, self.message = "invalid_objectives", message


def read(conn):
    """{"default_hours", "objectives": [{"label", "backup_max_age_hours"}]}, labels sorted."""
    default, by_label = DEFAULT_BACKUP_HOURS, {}
    for kind, label, hours in conn.execute(text(
            "SELECT kind, label, backup_max_age_hours FROM objectives ORDER BY id")):
        if kind == "default":
            default = hours
        elif kind == "label" and label:
            # a rename onto a label that already had one leaves two rows: the strictest holds
            by_label[label] = min(hours, by_label.get(label, hours))
    return {"default_hours": default,
            "objectives": [{"label": k, "backup_max_age_hours": v} for k, v in sorted(by_label.items())]}


def for_labels(table, labels):
    """The objective of an instance carrying `labels`: the strictest of theirs, else the default."""
    own = [(o["backup_max_age_hours"], o["label"]) for o in table["objectives"] if o["label"] in set(labels)]
    if own:
        hours, label = min(own)
        return {"hours": hours, "label": label}
    return {"hours": table["default_hours"], "label": None}


def _hours(value, where):
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_BACKUP_HOURS:
        raise ObjectiveError(f"{where}: a whole number of hours from 1 to {MAX_BACKUP_HOURS}.")
    return value


def parse(body):
    """The table a PUT asks for, normalised; ObjectiveError or LabelError otherwise."""
    if not isinstance(body, dict) or set(body) - {"default_hours", "objectives"} or "objectives" not in body \
            or "default_hours" not in body:
        raise ObjectiveError("Send default_hours and objectives.")
    default = _hours(body["default_hours"], "default_hours")
    rows = body["objectives"]
    if not isinstance(rows, list) or len(rows) > MAX_OBJECTIVES:
        raise ObjectiveError(f"objectives is a list of at most {MAX_OBJECTIVES}.")
    out = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"label", "backup_max_age_hours"}:
            raise ObjectiveError("Each objective is {label, backup_max_age_hours}.")
        label = label_store.normalise(row["label"])
        if label in out:
            raise ObjectiveError(f"{label}: named twice.")
        out[label] = _hours(row["backup_max_age_hours"], label)
    return {"default_hours": default,
            "objectives": [{"label": k, "backup_max_age_hours": v} for k, v in sorted(out.items())]}


def hold_against_writers(conn):
    """A table change runs wholly after another: two at once would each keep the rows the other inserted.
    Taken after hold_against_rename (scopes then objectives, the rename's order); SQLite's immediate
    transaction already serialises them."""
    if conn.dialect.name == "postgresql":
        conn.execute(text("LOCK TABLE objectives IN SHARE ROW EXCLUSIVE MODE"))


def write(conn, table, now):
    """Replace every objective in the caller's transaction, which already holds off a label rename."""
    conn.execute(text("DELETE FROM objectives"))
    conn.execute(text("INSERT INTO objectives (kind, label, backup_max_age_hours, updated_at) "
                      "VALUES ('default', NULL, :h, :t)"), {"h": table["default_hours"], "t": now})
    for row in table["objectives"]:
        conn.execute(text("INSERT INTO objectives (kind, label, backup_max_age_hours, updated_at) "
                          "VALUES ('label', :l, :h, :t)"),
                     {"l": row["label"], "h": row["backup_max_age_hours"], "t": now})


__all__ = ["ObjectiveError", "LabelError", "read", "for_labels", "parse", "hold_against_writers", "write"]
