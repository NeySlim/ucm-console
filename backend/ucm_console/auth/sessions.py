"""Server-side sessions: the cookie carries a random token, the base keeps its SHA-256 only."""
import hashlib
import hmac
import secrets

from flask import g, has_request_context
from sqlalchemy import text

from .. import db
from ..safe_text import clean
from . import clock

COOKIE = "__Host-ucm_console_session"
CSRF_HEADER = "X-CSRF-Token"
# second_factor: password accepted, code awaited; enrolling: only enrollment; active: signed in
STATES = ("second_factor", "enrolling", "active")
SECOND_FACTOR_TTL = 300


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_token(token):
    """Bound to the session token: a new session id gives a new CSRF token."""
    return hmac.new(token.encode(), b"ucm-console-csrf", hashlib.sha256).hexdigest()


def _issue(token):
    # the after_request hook sets the cookie and the X-CSRF-Token header of the response
    if has_request_context():
        g.auth_new_token = token


def create(conn, operator_id, state, address=None, user_agent=None):
    token = secrets.token_urlsafe(32)
    now = clock.now()
    conn.execute(
        text("INSERT INTO sessions (id_hash, public_id, operator_id, state, created_at, last_seen, address, "
             "user_agent) VALUES (:h, :p, :o, :s, :t, :t, :a, :u)"),
        {"h": token_hash(token), "p": secrets.token_hex(8), "o": operator_id, "s": state, "t": now,
         "a": str(address) if address else None, "u": clean(user_agent or "", 256) or None},
    )
    _issue(token)
    return token


def rotate(conn, old_hash, state=None):
    """A new id for one session, optionally a new state; its creation time restarts with it."""
    token = secrets.token_urlsafe(32)
    now = clock.now()
    params = {"new": token_hash(token), "old": old_hash, "t": now}
    sql = "UPDATE sessions SET id_hash = :new, last_seen = :t"
    if state is not None:
        sql += ", state = :s, created_at = :t"
        params["s"] = state
    conn.execute(text(sql + " WHERE id_hash = :old"), params)
    _issue(token)
    return token


def lookup(conn, token):
    if not token or len(token) > 128:
        return None
    return conn.execute(
        text("SELECT s.id_hash, s.public_id, s.operator_id, s.state, s.created_at, s.last_seen, "
             "o.username, o.display_name, o.role, o.state AS operator_state, o.must_change_password, "
             "o.totp_confirmed_at FROM sessions s JOIN operators o ON o.id = s.operator_id WHERE s.id_hash = :h"),
        {"h": token_hash(token)},
    ).mappings().first()


def touch(conn, id_hash):
    conn.execute(text("UPDATE sessions SET last_seen = :t WHERE id_hash = :h"), {"t": clock.now(), "h": id_hash})


def close(conn, id_hash):
    conn.execute(text("DELETE FROM sessions WHERE id_hash = :h"), {"h": id_hash})


def close_operator_sessions(conn, operator_id, keep_hash=None):
    """Close every session of an operator, but `keep_hash`; return how many."""
    if keep_hash:
        return conn.execute(text("DELETE FROM sessions WHERE operator_id = :o AND id_hash <> :k"),
                            {"o": operator_id, "k": keep_hash}).rowcount
    return conn.execute(text("DELETE FROM sessions WHERE operator_id = :o"), {"o": operator_id}).rowcount


def purge(conn, idle_seconds):
    """Drop the sessions nobody came back to close: idle ones, and second-factor steps never finished."""
    now = clock.now()
    conn.execute(text("DELETE FROM sessions WHERE (state <> 'second_factor' AND last_seen < :idle) "
                      "OR (state = 'second_factor' AND created_at < :pending)"),
                 {"idle": now - idle_seconds, "pending": now - SECOND_FACTOR_TTL})


def list_for(conn, operator_id):
    return conn.execute(
        text("SELECT id_hash, public_id, state, created_at, last_seen, address, user_agent FROM sessions "
             "WHERE operator_id = :o ORDER BY created_at"),
        {"o": operator_id},
    ).mappings().all()


def _renew(conn, operator_id):
    current = g.get("auth_session") if has_request_context() else None
    hashes = conn.execute(text("SELECT id_hash FROM sessions WHERE operator_id = :o"),
                          {"o": operator_id}).scalars().all()
    for old in hashes:
        token = secrets.token_urlsafe(32)
        conn.execute(text("UPDATE sessions SET id_hash = :new WHERE id_hash = :old"),
                     {"new": token_hash(token), "old": old})
        # only the session of this request learns its new id; any other cookie stops opening it
        if current is not None and current["id_hash"] == old:
            _issue(token)
    return len(hashes)


def renew_operator_sessions(operator_id, conn=None):
    """A new id for every open session of the operator (change of role or of scope); return how many."""
    if conn is not None:
        return _renew(conn, operator_id)
    with db.engine().begin() as own:
        return _renew(own, operator_id)
