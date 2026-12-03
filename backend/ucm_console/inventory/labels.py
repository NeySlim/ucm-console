"""Labels: their form, who uses them, and a rename that follows everywhere in one transaction."""
import re
from dataclasses import dataclass

from sqlalchemy import text

from ..auth import clock

MAX_LABEL = 64
_PART = r"[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?"
_FORM = re.compile(rf"^{_PART}(?::{_PART})?$")
MAX_PER_INSTANCE = 50


class LabelError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


@dataclass(frozen=True)
class Reference:
    """A column that names labels; `where` narrows it to the rows that do (column, value)."""
    table: str
    column: str
    where: tuple = ()


# operator scopes by label; a later lot that names labels (objectives) adds its column with register_reference
_REFERENCES = [Reference("operator_scopes", "value", (("kind", "labels"),))]
_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def register_reference(table, column, **where):
    if not all(_IDENT.match(n) for n in (table, column, *where)):
        raise ValueError("not a plain identifier")
    _REFERENCES.append(Reference(table, column, tuple(sorted(where.items()))))


def normalise(value):
    """`key:value` or one word, lower case, at most 64 characters; LabelError otherwise."""
    if not isinstance(value, str):
        raise LabelError("invalid_label", "A label is text.")
    label = value.strip().lower()
    if not label or len(label) > MAX_LABEL or not _FORM.match(label):
        raise LabelError("invalid_label", f"A label is key:value or one word, letters, digits, dot, dash or "
                                          f"underscore, at most {MAX_LABEL} characters.")
    return label


def normalise_list(values):
    if not isinstance(values, list) or len(values) > MAX_PER_INSTANCE:
        raise LabelError("invalid_label", f"Labels are a list of at most {MAX_PER_INSTANCE}.")
    return sorted({normalise(v) for v in values})


def _filter(ref):
    clause = " AND ".join(f'"{c}" = :w_{c}' for c, _ in ref.where)
    return clause, {f"w_{c}": v for c, v in ref.where}


def users(conn, label):
    """How many rows of each reference name the label."""
    found = {}
    for ref in _REFERENCES:
        clause, params = _filter(ref)
        sql = f'SELECT COUNT(*) FROM "{ref.table}" WHERE "{ref.column}" = :label' + (f" AND {clause}" if clause else "")
        count = conn.execute(text(sql), {"label": label, **params}).scalar_one()
        if count:
            found[f"{ref.table}.{ref.column}"] = count
    return found


def ensure(conn, names):
    now = clock.now()
    for name in names:
        if conn.execute(text("SELECT 1 FROM labels WHERE name = :n"), {"n": name}).first() is None:
            conn.execute(text("INSERT INTO labels (name, created_at) VALUES (:n, :t)"), {"n": name, "t": now})


def set_instance_labels(conn, instance_id, names):
    ensure(conn, names)
    conn.execute(text("DELETE FROM instance_labels WHERE instance_id = :i"), {"i": instance_id})
    for name in names:
        conn.execute(text("INSERT INTO instance_labels (instance_id, label) VALUES (:i, :l)"),
                     {"i": instance_id, "l": name})


def exists(conn, name):
    return conn.execute(text("SELECT 1 FROM labels WHERE name = :n"), {"n": name}).first() is not None


def hold_against_rename(conn):
    """First statement of a writer of instance_labels, of instance rows the rename's cascade reaches or of the
    objectives (PUT /objectives): it then runs wholly before or after a label rename (SHARE ROW EXCLUSIVE below),
    never holding a row the rename waits on."""
    if conn.dialect.name == "postgresql":
        conn.execute(text("LOCK TABLE operator_scopes IN ROW EXCLUSIVE MODE"))


def widened_by_rename(conn, old, new):
    """Operators whose label scope names `new` but not `old`: after the rename it matches `old`'s instances."""
    # no scope write may commit before the rename does, or it widens a scope the entry does not name;
    # SQLite's immediate transaction already holds every writer off
    if conn.dialect.name == "postgresql":
        conn.execute(text("LOCK TABLE operator_scopes IN SHARE ROW EXCLUSIVE MODE"))
    rows = conn.execute(text(
        "SELECT o.id, o.username FROM operators o JOIN operator_scopes s ON s.operator_id = o.id "
        "WHERE s.kind = 'labels' AND s.value = :new AND NOT EXISTS (SELECT 1 FROM operator_scopes t "
        "WHERE t.operator_id = o.id AND t.kind = 'labels' AND t.value = :old) ORDER BY o.id"),
        {"old": old, "new": new})
    return [{"operator_id": ident, "username": username} for ident, username in rows]


def rename(conn, old, new):
    """Rename in the caller's transaction: instances by the foreign key, every reference here."""
    if not exists(conn, old):
        raise LabelError("not_found", "Not found.", 404)
    if exists(conn, new):
        raise LabelError("label_exists", "A label of this name exists already.", 409)
    conn.execute(text("UPDATE labels SET name = :new WHERE name = :old"), {"new": new, "old": old})
    for ref in _REFERENCES:
        clause, params = _filter(ref)
        where = f'"{ref.column}" = :old' + (f" AND {clause}" if clause else "")
        if ref.table == "operator_scopes":
            # an operator that already names the new label keeps one row
            conn.execute(text(
                f"DELETE FROM operator_scopes WHERE {where} AND operator_id IN (SELECT operator_id FROM "
                f"operator_scopes WHERE value = :new AND {clause})"), {"old": old, "new": new, **params})
        conn.execute(text(f'UPDATE "{ref.table}" SET "{ref.column}" = :new WHERE {where}'),
                     {"old": old, "new": new, **params})


def delete(conn, name):
    """Delete a label no scope or objective names; the instances that carry it lose it."""
    # first statement: the cascade then never waits on instance_labels rows an edit holds while that edit
    # waits on this label row (its foreign key check)
    if conn.dialect.name == "postgresql":
        conn.execute(text("LOCK TABLE operator_scopes IN SHARE ROW EXCLUSIVE MODE"))
    if not exists(conn, name):
        raise LabelError("not_found", "Not found.", 404)
    used = users(conn, name)
    if used:
        raise LabelError("label_in_use", "A scope or an objective uses this label.", 409)
    conn.execute(text("DELETE FROM labels WHERE name = :n"), {"n": name})
