"""Secrets sealed under the console key (Fernet: AES-128-CBC and HMAC-SHA256), and its rotation."""
import os
import re

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app
from sqlalchemy import inspect, text

KEY_EXTENSION = "ucm_console.key"
# written by rotate-key before the database changes, moved onto master.key after the commit
PENDING_KEY_FILE_NAME = "master.key.new"
_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_REGISTRY: set = set()


class SealError(Exception):
    pass


class KeyMissing(RuntimeError):
    pass


class StartupRefused(RuntimeError):
    pass


def generate_key():
    return Fernet.generate_key()


def write_key_file(path, key):
    """Write a key file readable by its owner only; an existing file is never replaced."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, key + b"\n")
        os.fsync(fd)
    finally:
        os.close(fd)


def register(table, column):
    """Declare a column whose values are sealed: the start check and rotate-key cover it."""
    if not (_IDENT.match(table) and _IDENT.match(column)):
        raise ValueError(f"not a plain identifier: {table}.{column}")
    _REGISTRY.add((table, column))


def _current_key():
    key = current_app.extensions.get(KEY_EXTENSION)
    if not key:
        raise KeyMissing("no encryption key is configured: a secret cannot be sealed")
    return key


def seal(value, key=None):
    data = value.encode() if isinstance(value, str) else value
    return Fernet(key or _current_key()).encrypt(data).decode("ascii")


def unseal(token, key=None):
    try:
        return Fernet(key or _current_key()).decrypt(token).decode()
    except (InvalidToken, TypeError, ValueError):
        # from None: the token stays out of the trace
        raise SealError("a sealed value does not open with the console key") from None


def record_registry(engine):
    with engine.begin() as conn:
        for table, column in sorted(_REGISTRY):
            conn.execute(
                text("INSERT INTO sealed_columns (table_name, column_name) VALUES (:t, :c) "
                     "ON CONFLICT (table_name, column_name) DO NOTHING"),
                {"t": table, "c": column},
            )


def _present_columns(conn):
    """Registered columns (code and base) that exist in this base."""
    insp = inspect(conn)
    pairs = set(_REGISTRY)
    if insp.has_table("sealed_columns"):
        pairs |= {tuple(r) for r in conn.execute(text("SELECT table_name, column_name FROM sealed_columns"))}
    present = []
    for table, column in sorted(pairs):
        if not (_IDENT.match(table) and _IDENT.match(column)) or not insp.has_table(table):
            continue
        if column in {c["name"] for c in insp.get_columns(table)}:
            present.append((table, column))
    return present


def _unopened(conn, key):
    """The first column holding a value that `key` does not open, with the reason; None when all open."""
    for table, column in _present_columns(conn):
        values = conn.execute(
            text(f'SELECT DISTINCT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL')
        ).scalars()
        for value in values:
            if not key:
                return f"{table}.{column}", "missing"
            try:
                unseal(value, key)
            except SealError:
                return f"{table}.{column}", "wrong"
    return None


def _pending_opens(conn, pending_file):
    """Whether the key file left by an interrupted rotation opens every sealed value."""
    if pending_file is None or not pending_file.is_file():
        return False
    try:
        key = pending_file.read_bytes().strip()
        Fernet(key)
    except (OSError, ValueError):
        return False
    return _unopened(conn, key) is None


def check_start(engine, key, pending_file=None):
    """Refuse to start when sealed values exist and the key is missing or does not open every one.

    A `pending_file` (master.key.new) that opens them all is named in the refusal, never used.
    """
    with engine.connect() as conn:
        found = _unopened(conn, key)
        if found is None:
            return
        where, reason = found
        if reason == "missing":
            message = (f"{where} holds sealed values and no encryption key is configured: "
                       "set CONSOLE_KEY_ENCRYPTION_KEY or restore master.key in the data directory")
        else:
            message = f"the configured encryption key does not open the sealed values of {where}"
        if _pending_opens(conn, pending_file):
            message += ("; master.key.new in the data directory opens them all: a key rotation stopped "
                        "after the database changed, " + ("use that key as master.key" if reason == "missing"
                                                          else "put that key in place of the configured one"))
        raise StartupRefused(message)


def _reseal(old_f, new_f, token):
    try:
        plain = old_f.decrypt(token)
    except InvalidToken:
        raise SealError("a sealed value does not open with the current key: nothing was rotated") from None
    return new_f.encrypt(plain).decode("ascii")


def rotate(engine, old_key, new_key, on_write=None):
    """Reseal every registered column in one transaction; on any error the old key still opens all.

    `on_write(conn, count)` runs inside that transaction, after the last value.
    """
    old_f, new_f = Fernet(old_key), Fernet(new_key)
    count = 0
    with engine.connect().execution_options(sqlite_immediate=True) as conn:
        with conn.begin():
            for table, column in _present_columns(conn):
                tokens = conn.execute(
                    text(f'SELECT DISTINCT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL')
                ).scalars().all()
                for token in tokens:
                    # Fernet tokens are unique: the old token itself identifies its rows
                    result = conn.execute(
                        text(f'UPDATE "{table}" SET "{column}" = :new WHERE "{column}" = :old'),
                        {"new": _reseal(old_f, new_f, token), "old": token},
                    )
                    count += result.rowcount
            if on_write is not None:
                on_write(conn, count)
    return count
