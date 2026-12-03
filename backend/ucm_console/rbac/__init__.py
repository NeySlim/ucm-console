"""Scopes: which instances each operator sees, counts and reaches; fills the scope resolver of the policy."""
from flask import Blueprint

from .. import policy

bp = Blueprint("rbac", __name__, url_prefix="/api/v1")

from . import routes  # noqa: E402,F401
from .matrix import ROLE_INFO, matrix_faults, roles  # noqa: E402,F401
from .scopes import KINDS, Scope, ScopeError, read_scope, write_scope  # noqa: E402,F401
from .visibility import (  # noqa: E402,F401
    INSTANCE_ARG, Instance, fleet, instance_or_404, instances_in_view, resolve, scope_of,
    set_instance_source, visible_instances,
)


@bp.record_once
def _install(state):
    policy.set_scope_resolver(state.app, resolve)
