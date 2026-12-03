"""Step-up: a route declared fresh_code=True runs only with a valid code in X-Fresh-Code, spent by the check."""
from flask import g, request

from .. import audit_sink
from . import lockout, store, totp

HEADER = "X-Fresh-Code"


def check(operator, declaration):
    """The fresh_code_checker of the policy: runs before the view, so a refused code changes nothing."""
    code = request.headers.get(HEADER, "")
    operator_id = getattr(operator, "id", None)
    if not code or not isinstance(operator_id, int):
        return False
    address = g.get("client_address")
    with store.transaction() as conn:
        row = store.by_id(conn, operator_id)
        if row is None or row["state"] != "active":
            return False
        lockout.serialise(conn, row["username"], address)
        if lockout.locked_seconds(conn, row["username"], address):
            accepted = False
        else:
            accepted = totp.consume_code(conn, row, code)
            if not accepted:
                lockout.record_failure(conn, row["username"], address)
        if not accepted:
            audit_sink.record("step_up_failed", "refused", details={"action": declaration.action}, conn=conn)
    return accepted
