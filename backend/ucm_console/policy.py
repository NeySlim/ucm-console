"""Access policy: every route declares action, minimal role, scope and fresh code; anything else is refused."""
from dataclasses import dataclass, field

from flask import current_app, g, request

from .safe_text import clean

PUBLIC = "public"
ROLES = ("fleet_viewer", "fleet_operator", "console_admin")
SCOPES = ("none", "fleet", "instance")
_ATTR = "__ucm_console_policy__"
_POINTS = "ucm_console.policy"


@dataclass(frozen=True)
class Declaration:
    action: str
    role: str
    scope: str
    fresh_code: bool
    # validate(conn, operator_row) -> refusal or None: checked once the code is known good, before it is spent
    validate: object = field(default=None, compare=False)


@dataclass
class ExtensionPoints:
    # operator_loader() -> operator or None (sessions, B2)
    operator_loader: object = None
    # scope_resolver(operator, declaration, view_args) -> bool (scopes, B3)
    scope_resolver: object = None
    # fresh_code_checker(operator, declaration) -> True, False, or a refusal of its own (step-up, B2)
    fresh_code_checker: object = None


def policy(*, action, role, scope="none", fresh_code=False, validate=None):
    if role != PUBLIC and role not in ROLES:
        raise ValueError(f"unknown role {role!r}")
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope!r}")
    if role == PUBLIC and (scope != "none" or fresh_code):
        raise ValueError("a public route has no scope and no fresh code")
    if not action:
        raise ValueError("a route names its action")
    if validate is not None and not fresh_code:
        raise ValueError("validate belongs to a route with a fresh code")
    declaration = Declaration(action, role, scope, bool(fresh_code), validate)

    # the function itself carries the declaration, whatever the order of the decorators
    def mark(view):
        setattr(view, _ATTR, declaration)
        return view

    return mark


def declaration_of(view):
    return getattr(view, _ATTR, None)


def points(app):
    return app.extensions.setdefault(_POINTS, ExtensionPoints())


def set_operator_loader(app, loader):
    points(app).operator_loader = loader


def set_scope_resolver(app, resolver):
    points(app).scope_resolver = resolver


def set_fresh_code_checker(app, checker):
    points(app).fresh_code_checker = checker


def _rank(role):
    return ROLES.index(role) if role in ROLES else -1


def enforce():
    """before_request: refuse by default; an unmatched URL goes on to its 404 or 405."""
    from .http import error

    if request.url_rule is None:
        return None
    declaration = declaration_of(current_app.view_functions.get(request.endpoint))
    if declaration is None:
        current_app.logger.warning("refused a route without policy: %s", clean(request.endpoint, 120))
        return error("unclassified_route", "This route is not classified.", 403)
    g.policy = declaration
    ext = points(current_app)
    if "operator" not in g:
        g.operator = ext.operator_loader() if ext.operator_loader else None
    if declaration.role == PUBLIC:
        return None
    if g.operator is None:
        return error("unauthenticated", "Sign in first.", 401)
    if _rank(getattr(g.operator, "role", None)) < _rank(declaration.role):
        return error("forbidden", "Your role does not allow this action.", 403)
    if declaration.scope != "none":
        if ext.scope_resolver is None:
            return error("scope_unavailable", "Scopes are not available yet.", 403)
        if not ext.scope_resolver(g.operator, declaration, dict(request.view_args or {})):
            # outside the scope answers as unknown
            return error("not_found", "Not found.", 404)
    if declaration.fresh_code:
        if ext.fresh_code_checker is None:
            return error("fresh_code_unavailable", "This action needs a fresh code, which cannot be checked yet.", 403)
        verdict = ext.fresh_code_checker(g.operator, declaration)
        if verdict is not True:
            return verdict or error("fresh_code_required", "This action needs a fresh code.", 403)
    return None
