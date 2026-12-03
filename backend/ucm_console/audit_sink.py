"""Where audit entries go: memory by default, the chained journal once the audit lot plugs it in."""
import datetime

from flask import current_app, g, has_app_context, has_request_context, request

from .safe_text import clean

SINK_KEY = "ucm_console.audit_sink"
RESULTS = ("ok", "failed", "refused")


class MemorySink:
    def __init__(self):
        self.entries = []

    def write(self, entry):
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
        return getattr(operator, "id", None), getattr(operator, "role", None)
    return "system", None


def record(action, result, instance=None, details=None):
    """Write one entry; an error of the sink reaches the caller, so the action can fail with it."""
    if result not in RESULTS:
        raise ValueError(f"unknown audit result {result!r}")
    actor, role = _actor() if has_app_context() else ("system", None)
    entry = {
        "at": datetime.datetime.now(datetime.UTC).isoformat(timespec="milliseconds"),
        "actor": actor,
        "role": role,
        "address": str(g.get("client_address")) if has_request_context() and g.get("client_address") else None,
        "user_agent": clean(request.user_agent.string, 256) if has_request_context() else None,
        "action": action,
        "result": result,
        "instance": instance,
        "details": details,
    }
    get_sink(current_app).write(entry)
    return entry
