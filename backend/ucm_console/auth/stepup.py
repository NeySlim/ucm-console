"""Step-up: a route declared fresh_code=True runs only with a valid code in X-Fresh-Code.

The code is spent once the route's own validation has passed, before the view runs.
"""
from flask import g, jsonify, request

from .. import audit_sink
from . import lockout, store, totp

HEADER = "X-Fresh-Code"


def _locked(seconds):
    resp = jsonify({"error": {"code": "locked", "message": "Too many failed attempts. Try again later.",
                              "retry_after": seconds}})
    resp.headers["Retry-After"] = str(seconds)
    return resp, 429


def check(operator, declaration):
    """The fresh_code_checker of the policy: runs before the view, so a refused code changes nothing.

    Order: lock, code, the route's own validation, then the code is spent; a request its validate hook refuses
    leaves the code unspent, and the route's checks are never reached without a good code.
    """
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
        locked = lockout.locked_seconds(conn, row["username"], address)
        refusal = None
        if locked:
            accepted, refusal = False, _locked(locked)
        elif not totp.code_is_good(conn, row, code):
            accepted = False
            lockout.record_failure(conn, row["username"], address)
        elif declaration.validate and (refusal := declaration.validate(conn, row)) is not None:
            return refusal
        else:
            accepted = totp.consume_code(conn, row, code)
        if not accepted:
            audit_sink.record("step_up_failed", "refused", details={"action": declaration.action}, conn=conn)
    return refusal or accepted
