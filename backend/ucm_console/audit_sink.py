"""Where audit entries go: memory by default, the chained journal (package `audit`) once it is registered."""
import datetime

from flask import current_app, g, has_app_context, has_request_context, request

from .safe_text import clean

SINK_KEY = "ucm_console.audit_sink"
RESULTS = ("ok", "failed", "refused")
# the one vocabulary of audit actions (docs/API.md, "Audit actions"); a lot that audits a new act adds it here
ACTIONS = frozenset({
    "password_accepted", "sign_in", "sign_in_failed", "unknown_account", "sign_out", "step_up_failed",
    "password_changed", "second_factor_enrolled", "backup_codes_renewed", "sessions_closed",
    "operator_created", "operator_updated", "operator_password_reset", "operator_second_factor_reset",
    "operator_unlocked",
    "settings_changed", "key_rotated", "audit_verified", "audit_exported",
    "instance_added", "instance_edited", "instance_removed", "tls_trusted", "identity_accepted", "key_replaced",
    "inventory_exported", "label_created", "label_renamed", "label_deleted", "scope_changed", "out_of_scope",
    "poll_requested", "objectives_changed", "alert_acknowledged", "report_generated",
})


class MemorySink:
    def __init__(self):
        self.entries = []

    def write(self, entry, conn=None):
        self.entries.append(entry)


def set_sink(app, sink):
    app.extensions[SINK_KEY] = sink


def get_sink(app):
    return app.extensions.setdefault(SINK_KEY, MemorySink())


def memory_entries(app):
    sink = get_sink(app)
    return list(sink.entries) if isinstance(sink, MemorySink) else []


def _actor():
    if g.get("actor"):
        return g.actor, None
    operator = g.get("operator")
    if operator is not None:
        actor = getattr(operator, "id", None)
        return (None if actor is None else str(actor)), getattr(operator, "role", None)
    return "system", None


def _instance(instance, name):
    """An instance given by its id, a mapping or an object with `id` and `name`; the name as it is now."""
    if instance is None:
        return None, name
    if isinstance(instance, dict):
        instance, name = instance.get("id"), name or instance.get("name")
    elif hasattr(instance, "id"):
        instance, name = instance.id, name or getattr(instance, "name", None)
    return (None if instance is None else str(instance)), name


def record(action, result, instance=None, details=None, *, instance_name=None, conn=None):
    """Write one entry; an error of the sink reaches the caller, so the action can fail with it.

    With `conn`, the entry joins that transaction and commits or rolls back with the action.
    """
    if action not in ACTIONS:
        raise ValueError(f"unknown audit action {action!r}")
    if result not in RESULTS:
        raise ValueError(f"unknown audit result {result!r}")
    actor, role = _actor() if has_app_context() else ("system", None)
    instance_id, instance_name = _instance(instance, instance_name)
    entry = {
        "at": datetime.datetime.now(datetime.UTC).isoformat(timespec="milliseconds"),
        "actor": actor,
        "role": role,
        "address": str(g.get("client_address")) if has_request_context() and g.get("client_address") else None,
        "user_agent": clean(request.user_agent.string, 256) if has_request_context() else None,
        "action": action,
        "result": result,
        "instance_id": instance_id,
        "instance_name": instance_name,
        "details": details,
    }
    sink = get_sink(current_app)
    written = sink.write(entry, conn) if conn is not None else sink.write(entry)
    return written if isinstance(written, dict) else entry
