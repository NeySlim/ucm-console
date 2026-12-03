"""Operators, sessions and the mandatory second factor; fills the operator loader and the fresh-code checker."""
from flask import Blueprint

from .. import crypto, policy

bp = Blueprint("auth", __name__, url_prefix="/api/v1")

crypto.register("operators", "totp_secret")

from . import cli_commands, guard, routes, stepup  # noqa: E402,F401
from .sessions import renew_operator_sessions  # noqa: E402,F401


@bp.record_once
def _install(state):
    app = state.app
    hooks = app.before_request_funcs.setdefault(None, [])
    # the session is read after the access list and before the policy, which asks the loader for it
    hooks.insert(hooks.index(policy.enforce), guard.resolve_session)
    policy.set_operator_loader(app, guard.load_operator)
    policy.set_fresh_code_checker(app, stepup.check)


bp.after_app_request(guard.set_cookie)
