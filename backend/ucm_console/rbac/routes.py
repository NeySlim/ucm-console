"""Routes: the scope of an operator (console_admin), and the roles with what each may do."""
from flask import request

from .. import audit_sink, db
from ..auth import renew_operator_sessions, store
from ..http import error, ok
from ..policy import policy
from . import bp
from .matrix import ROLE_INFO, roles
from .scopes import ScopeError, parse, read_scope, write_scope
from .visibility import fleet


def _view(operator_id, role, scope):
    out = scope.as_dict() if scope else {"kind": None, "values": []}
    whole = ROLE_INFO.get(role, {}).get("whole_fleet", False) or (scope is not None and scope.kind == "all")
    return {"operator_id": operator_id, **out, "whole_fleet": whole}


@bp.get("/roles")
@policy(action="roles.read", role="fleet_viewer")
def list_roles():
    return ok(roles())


@bp.get("/operators/<int:operator_id>/scope")
@policy(action="operators.scope.read", role="console_admin")
def read_operator_scope(operator_id):
    with db.engine().connect() as conn:
        row = store.by_id(conn, operator_id)
        if row is None:
            return error("not_found", "Not found.", 404)
        return ok(_view(operator_id, row["role"], read_scope(conn, operator_id)))


@bp.put("/operators/<int:operator_id>/scope")
@policy(action="operators.scope.change", role="console_admin", fresh_code=True)
def change_operator_scope(operator_id):
    body = request.get_json(silent=True)
    with store.transaction() as conn:
        row = store.by_id(conn, operator_id, for_update=True)
        if row is None:
            return error("not_found", "Not found.", 404)
        try:
            scope = parse(body, set(fleet(conn)))
        except ScopeError as exc:
            refused = exc
        else:
            refused = None
            before = read_scope(conn, operator_id)
            write_scope(conn, operator_id, scope)
            # the operator's open sessions get new ids: the next request applies the new scope
            renew_operator_sessions(operator_id, conn)
            audit_sink.record("scope_changed", "ok", details={
                "operator_id": operator_id, "before": before.as_dict() if before else None,
                "after": scope.as_dict()}, conn=conn)
            view = _view(operator_id, row["role"], scope)
    if refused is not None:
        audit_sink.record("scope_changed", "refused", details={"operator_id": operator_id, "reason": refused.code})
        return error(refused.code, refused.message, 400)
    return ok(view)
