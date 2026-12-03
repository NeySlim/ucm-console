"""Where audit entries go: memory by default, the chained journal (package `audit`) once it is registered."""
import datetime

from flask import current_app, g, has_app_context, has_request_context, request

from .safe_text import clean

SINK_KEY = "ucm_console.audit_sink"
RESULTS = ("ok", "failed", "refused")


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
