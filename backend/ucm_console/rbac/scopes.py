"""Scopes in the base: read, validated and written; one kind per operator, an empty scope never stored."""
from dataclasses import dataclass

from sqlalchemy import text

KINDS = ("all", "labels", "instances")
MAX_VALUES = 500
MAX_LABEL = 64


@dataclass(frozen=True)
class Scope:
    kind: str
    values: tuple = ()

    def as_dict(self):
        return {"kind": self.kind, "values": list(self.values)}


class ScopeError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _label(value):
    if not isinstance(value, str):
        raise ScopeError("invalid_scope", "A label is text.")
    label = value.strip().lower()
    if len(label) > MAX_LABEL or any(c.isspace() or not c.isprintable() for c in label):
        raise ScopeError("invalid_scope", f"A label has 1 to {MAX_LABEL} characters, without spaces.")
    return label


def _instance(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ScopeError("invalid_scope", "An instance is named by its numeric id.")
    return value


def parse(body, known_instances):
    """A Scope from an API body; raise ScopeError('scope_empty' or 'invalid_scope')."""
    if not isinstance(body, dict) or body.get("kind") not in KINDS or set(body) - {"kind", "values"}:
        raise ScopeError("invalid_scope", f"Send a kind ({', '.join(KINDS)}) and its values.")
    kind, raw = body["kind"], body.get("values", [])
    if not isinstance(raw, list) or len(raw) > MAX_VALUES:
        raise ScopeError("invalid_scope", f"Values are a list of at most {MAX_VALUES} items.")
    if kind == "all":
        if raw:
            raise ScopeError("invalid_scope", "The whole fleet takes no values.")
        return Scope("all")
    if kind == "labels":
        values = sorted({label for label in map(_label, raw) if label})
    else:
        values = sorted({_instance(v) for v in raw})
        unknown = [v for v in values if v not in known_instances]
        if unknown:
            raise ScopeError("invalid_scope", "Some of these instances do not exist.")
    if not values:
        raise ScopeError("scope_empty", "A scope names at least one label or instance.")
    return Scope(kind, tuple(values))


def read_scope(conn, operator_id):
    """The recorded scope of an operator, or None: an operator without one sees no instance."""
    rows = conn.execute(text("SELECT kind, value FROM operator_scopes WHERE operator_id = :o ORDER BY value"),
                        {"o": operator_id}).all()
    kinds = {kind for kind, _ in rows}
    if len(kinds) != 1:
        return None
    kind = kinds.pop()
    if kind == "all":
        return Scope("all")
    if kind == "labels":
        return Scope(kind, tuple(sorted(v for _, v in rows)))
    if kind == "instances":
        return Scope(kind, tuple(sorted(int(v) for _, v in rows)))
    return None


def write_scope(conn, operator_id, scope):
    """Replace the scope of an operator in the caller's transaction."""
    conn.execute(text("DELETE FROM operator_scopes WHERE operator_id = :o"), {"o": operator_id})
    values = [""] if scope.kind == "all" else [str(v) for v in scope.values]
    for value in values:
        conn.execute(text("INSERT INTO operator_scopes (operator_id, kind, value) VALUES (:o, :k, :v)"),
                     {"o": operator_id, "k": scope.kind, "v": value})
