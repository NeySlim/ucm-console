"""Request hooks: the session behind the cookie, its idle expiry, the CSRF check, and the cookie of the response."""
import hmac

from flask import g, request

from .. import db, settings
from . import clock, sessions, store

IDLE_MINUTES = "session.idle_minutes"
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# last_seen is written at most this often: idle expiry is exact to these seconds
TOUCH_EVERY = 15

settings.define(IDLE_MINUTES, "int", 30, (5, 1440))


def _expired(row, idle_seconds, now):
    if row["operator_state"] != "active":
        return True
    if row["state"] == "second_factor":
        return now - row["created_at"] > sessions.SECOND_FACTOR_TTL
    return now - row["last_seen"] > idle_seconds


def resolve_session():
    """before_request, ahead of the policy: g.auth_session, g.auth_operator (active sessions only)."""
    from ..http import error

    g.auth_session = None
    g.auth_operator = None
    if request.url_rule is None or not request.path.startswith("/api/"):
        return None
    token = request.cookies.get(sessions.COOKIE)
    if not token:
        return None
    idle = settings.get(IDLE_MINUTES) * 60
    with db.engine().connect() as conn:
        row = sessions.lookup(conn, token)
    if row is None:
        g.auth_clear_cookie = True
        return None
    now = clock.now()
    if _expired(row, idle, now):
        with store.transaction() as conn:
            sessions.close(conn, row["id_hash"])
        g.auth_clear_cookie = True
        g.auth_expired = True
        return None
    # a write is refused before anything runs, the fresh-code check included
    if request.method in WRITE_METHODS:
        sent = request.headers.get(sessions.CSRF_HEADER, "")
        if not hmac.compare_digest(sent.encode(), sessions.csrf_token(token).encode()):
            return error("csrf_refused", "This request lacks the token of its session.", 403)
    if now - row["last_seen"] >= TOUCH_EVERY:
        with store.transaction() as conn:
            sessions.touch(conn, row["id_hash"])
    g.auth_session = dict(row)
    g.auth_token = token
    if row["state"] == "active":
        g.auth_operator = store.Operator(row["operator_id"], row["username"], row["display_name"], row["role"])
    return None


def load_operator():
    return g.get("auth_operator")


def set_cookie(resp):
    """after_request: a new session id goes out with its CSRF token; a dead one is cleared."""
    from ..http import error

    token = g.get("auth_new_token")
    # a failed request rolled back the session it was creating: its id is never sent
    if token and resp.status_code < 500:
        resp.set_cookie(sessions.COOKIE, token, secure=True, httponly=True, samesite="Strict", path="/")
        resp.headers[sessions.CSRF_HEADER] = sessions.csrf_token(token)
    elif g.get("auth_clear_cookie"):
        resp.delete_cookie(sessions.COOKIE, secure=True, httponly=True, samesite="Strict", path="/")
    refused = resp.get_json(silent=True) if resp.status_code == 401 and resp.is_json else None
    if g.get("auth_expired") and (refused or {}).get("error", {}).get("code") == "unauthenticated":
        body, _ = error("session_expired", "Your session expired after inactivity. Sign in again.", 401)
        resp.set_data(body.get_data())
    return resp
