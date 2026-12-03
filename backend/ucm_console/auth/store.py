"""Operators in the base: creation, lookup, and the rule that keeps one active console_admin."""
import re
import secrets
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy import text

from .. import db
from ..policy import ROLES
from . import clock, passwords

USERNAME = re.compile(r"^[a-z0-9][a-z0-9._@-]{0,63}$")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,189}$")
OPERATOR_STATES = ("active", "disabled")
MIN_PASSWORD = 12
MAX_PASSWORD = 1024
COLUMNS = ("id, username, display_name, email, role, state, password_hash, must_change_password, "
           "totp_secret, totp_confirmed_at, totp_last_step, last_sign_in_at, created_at, updated_at")


class OperatorError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass(frozen=True)
class Operator:
    """What the policy and the audit see of a signed-in operator."""
    id: int
    username: str
    display_name: str
    role: str
    scope: object = None


@contextmanager
def transaction(engine=None):
    """A write transaction; on SQLite it takes the write lock at BEGIN, so read-then-write never deadlocks."""
    with (engine or db.engine()).connect().execution_options(sqlite_immediate=True) as conn:
        with conn.begin():
            yield conn


def temporary_password():
    return secrets.token_urlsafe(18)


def check_new_password(password):
    if not isinstance(password, str) or not (MIN_PASSWORD <= len(password) <= MAX_PASSWORD):
        raise OperatorError("weak_password", f"A password has {MIN_PASSWORD} to {MAX_PASSWORD} characters.")
    if not utf8_text(password):
        raise OperatorError("weak_password", "A password is UTF-8 text.")
    return password


def utf8_text(value):
    """A lone surrogate (JSON allows \\ud800) cannot be encoded, hashed or stored."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def normalise(fields, partial=False):
    """Validated operator fields; raise OperatorError('invalid_operator')."""
    out = {}
    if "username" in fields or not partial:
        name = fields.get("username")
        name = name.strip().lower() if isinstance(name, str) else ""
        if not USERNAME.match(name):
            raise OperatorError("invalid_operator", "A username has 1 to 64 of a-z 0-9 . _ @ -.")
        out["username"] = name
    if "display_name" in fields or not partial:
        display = fields.get("display_name", out.get("username"))
        if not isinstance(display, str) or not (1 <= len(display.strip()) <= 200):
            raise OperatorError("invalid_operator", "A display name has 1 to 200 characters.")
        out["display_name"] = display.strip()
    if "email" in fields or not partial:
        email = fields.get("email") or ""
        if not isinstance(email, str) or (email and not EMAIL.match(email.strip())):
            raise OperatorError("invalid_operator", "This e-mail address is not valid.")
        out["email"] = email.strip()
    if "role" in fields or not partial:
        if fields.get("role") not in ROLES:
            raise OperatorError("invalid_operator", "Unknown role.")
        out["role"] = fields["role"]
    if "state" in fields:
        if fields["state"] not in OPERATOR_STATES:
            raise OperatorError("invalid_operator", "Unknown state.")
        out["state"] = fields["state"]
    return out


def create(conn, username, display_name, email, role, password):
    """A new operator who must change this password and enrol a second factor; return its id."""
    fields = normalise({"username": username, "display_name": display_name or username,
                        "email": email, "role": role})
    if conn.execute(text("SELECT 1 FROM operators WHERE username = :u"), {"u": fields["username"]}).first():
        raise OperatorError("username_taken", "This username is taken.", 409)
    now = clock.now()
    return conn.execute(
        text("INSERT INTO operators (username, display_name, email, role, state, password_hash, "
             "must_change_password, created_at, updated_at) "
             "VALUES (:u, :d, :e, :r, 'active', :p, 1, :t, :t) RETURNING id"),
        {"u": fields["username"], "d": fields["display_name"], "e": fields["email"], "r": fields["role"],
         "p": passwords.hash_password(password), "t": now},
    ).scalar_one()


def by_id(conn, operator_id, for_update=False):
    sql = f"SELECT {COLUMNS} FROM operators WHERE id = :i"
    if for_update and conn.dialect.name == "postgresql":
        sql += " FOR UPDATE"
    return conn.execute(text(sql), {"i": operator_id}).mappings().first()


def by_username(conn, username):
    if not isinstance(username, str):
        return None
    return conn.execute(text(f"SELECT {COLUMNS} FROM operators WHERE username = :u"),
                        {"u": username.strip().lower()}).mappings().first()


def all_operators(conn):
    return conn.execute(text(f"SELECT {COLUMNS} FROM operators ORDER BY username")).mappings().all()


def update(conn, operator_id, **values):
    values["updated_at"] = clock.now()
    assignments = ", ".join(f"{k} = :{k}" for k in values)
    conn.execute(text(f"UPDATE operators SET {assignments} WHERE id = :id"), {**values, "id": operator_id})


def lock_admins(conn):
    """The ids of the active console_admins, their rows locked until the end of the transaction.

    FOR UPDATE on PostgreSQL, in id order so two transactions never wait on each other; on SQLite the
    write lock taken at BEGIN already serialises: two admins demoting each other cannot both pass."""
    sql = "SELECT id FROM operators WHERE role = 'console_admin' AND state = 'active' ORDER BY id"
    if conn.dialect.name == "postgresql":
        sql += " FOR UPDATE"
    return set(conn.execute(text(sql)).scalars().all())


def keeps_an_admin(admins, target_id, new_role, new_state):
    """False when this change would leave no active console_admin among the locked `admins`."""
    if target_id not in admins or (new_role == "console_admin" and new_state == "active"):
        return True
    return len(admins - {target_id}) > 0


def public(row, open_sessions=None):
    """An operator as the API shows it: never a hash, a secret or a step."""
    out = {
        "id": row["id"], "username": row["username"], "display_name": row["display_name"],
        "email": row["email"], "role": row["role"], "state": row["state"],
        "second_factor_enrolled": row["totp_confirmed_at"] is not None,
        "second_factor_since": row["totp_confirmed_at"], "last_sign_in_at": row["last_sign_in_at"],
        "must_change_password": bool(row["must_change_password"]),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }
    if open_sessions is not None:
        out["open_sessions"] = open_sessions
    return out
