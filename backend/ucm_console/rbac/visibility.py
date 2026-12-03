"""Which instances an operator sees: computed at each request from the base, never cached."""
from dataclasses import dataclass

from flask import abort, current_app, has_app_context
from sqlalchemy import inspect, text

from .. import audit_sink, db
from ..http import error
from .scopes import ScopeError, _label, read_scope

ADMIN = "console_admin"
SCOPED_ROLES = ("fleet_viewer", "fleet_operator")
# the view argument that names the instance of a route declared scope='instance'
INSTANCE_ARG = "instance_id"
_SOURCE = "ucm_console.rbac.instance_source"


@dataclass(frozen=True)
class Instance:
    id: int
    name: str
    address: str
    labels: frozenset


def _tables_source(conn):
    """The instances and their labels from `instances (id, name, url)` and `instance_labels (instance_id, label)`."""
    tables = inspect(conn)
    if not tables.has_table("instances"):
        return []
    labels = {}
    if tables.has_table("instance_labels"):
        for ident, label in conn.execute(text("SELECT instance_id, label FROM instance_labels")):
            labels.setdefault(ident, set()).add(label)
    rows = conn.execute(text("SELECT id, name, url FROM instances")).all()
    return [Instance(i, n, u, frozenset(labels.get(i, ()))) for i, n, u in rows]


def set_instance_source(app, source):
    """source(conn) -> iterable of Instance: the inventory gives its own when its tables differ."""
    app.extensions[_SOURCE] = source


def fleet(conn):
    """Every instance, by id."""
    source = current_app.extensions.get(_SOURCE, _tables_source) if has_app_context() else _tables_source
    return {i.id: i for i in source(conn)}


def _visible(conn, operator, instances):
    role = getattr(operator, "role", None)
    if role == ADMIN:
        return set(instances)
    operator_id = getattr(operator, "id", None)
    if role not in SCOPED_ROLES or not isinstance(operator_id, int):
        return set()
    scope = read_scope(conn, operator_id)
    if scope is None:
        return set()
    if scope.kind == "all":
        return set(instances)
    if scope.kind == "labels":
        wanted = set(scope.values)
        return {i.id for i in instances.values() if i.labels & wanted}
    return set(scope.values) & set(instances)


def visible_instances(operator, conn=None):
    """The ids of the instances in the operator's scope, sorted: every list and count is computed on them."""
    if conn is None:
        with db.engine().connect() as own:
            return visible_instances(operator, own)
    return sorted(_visible(conn, operator, fleet(conn)))


def scope_of(operator, conn=None):
    """The shell's scope choices: `whole_fleet`, the count of `instances` in scope, and `labels` with their count on
    them: every carried label for the whole fleet, else the labels the scope is made of (none for a list of ids)."""
    if conn is None:
        with db.engine().connect() as own:
            return scope_of(operator, own)
    instances = fleet(conn)
    visible = _visible(conn, operator, instances)
    role, operator_id = getattr(operator, "role", None), getattr(operator, "id", None)
    scope = read_scope(conn, operator_id) if role in SCOPED_ROLES and isinstance(operator_id, int) else None
    whole = role == ADMIN or (scope is not None and scope.kind == "all")
    counts = {}
    for ident in visible:
        for label in instances[ident].labels:
            counts[label] = counts.get(label, 0) + 1
    if whole:
        names = sorted(counts)
    elif scope is not None and scope.kind == "labels":
        names = sorted(set(scope.values))
    else:
        names = []
    return {"whole_fleet": whole, "instances": len(visible),
            "labels": [{"name": n, "instances": counts.get(n, 0)} for n in names]}


def instances_in_view(operator, scope=None, conn=None):
    """visible_instances narrowed to the label the interface chose (its `scope` parameter; empty or blank: the whole scope).

    Always a subset of visible_instances: a label outside the scope answers like an unknown one."""
    if conn is None:
        with db.engine().connect() as own:
            return instances_in_view(operator, scope, own)
    instances = fleet(conn)
    visible = _visible(conn, operator, instances)
    # blank, like empty, is the whole scope: no label was chosen
    if scope is None or (isinstance(scope, str) and not scope.strip()):
        return sorted(visible)
    try:
        label = _label(scope)
    except ScopeError:
        return []
    return sorted(i for i in visible if label in instances[i].labels)


def _as_id(value):
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def find(operator, ident, action):
    """The instance if it is in scope; else None, and a non-admin's request is audited as outside the scope.

    An unknown id is audited the same way, so the two cost the same and answer the same."""
    ident = _as_id(ident)
    with db.engine().connect() as conn:
        instances = fleet(conn)
        visible = _visible(conn, operator, instances)
    if ident in visible:
        return instances[ident]
    if getattr(operator, "role", None) != ADMIN:
        known = instances.get(ident)
        audit_sink.record("out_of_scope", "refused", instance=known or (None if ident is None else ident),
                          details={"action": action, "known": known is not None})
    return None


def not_found():
    return error("not_found", "Not found.", 404)


def instance_or_404(operator, ident):
    """The instance, or the 404 of an unknown one: outside the scope and unknown answer alike."""
    from flask import g, request

    declaration = g.get("policy")
    instance = find(operator, ident, declaration.action if declaration else request.endpoint)
    if instance is None:
        resp, status = not_found()
        resp.status_code = status
        abort(resp)
    return instance


def resolve(operator, declaration, view_args):
    """The scope_resolver of the policy: a fleet route filters itself, an instance route must name one in scope."""
    if declaration.scope == "fleet":
        return True
    if declaration.scope == "instance":
        return find(operator, view_args.get(INSTANCE_ARG), declaration.action) is not None
    return False
