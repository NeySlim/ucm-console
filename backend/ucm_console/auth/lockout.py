"""Sign-in lockout per account name and per address, and a rate limit per address (an IPv6 /64)."""
import ipaddress

from sqlalchemy import text

from .. import settings
from . import clock

LOCKOUT_THRESHOLD = "sign_in.lockout_threshold"
ADDRESS_LOCKOUT_THRESHOLD = "sign_in.address_lockout_threshold"
LOCKOUT_MINUTES = "sign_in.lockout_minutes"
# sign-in and second-factor attempts per address and per minute, failed or not
RATE_LIMIT = 30
RATE_WINDOW = 60

settings.define(LOCKOUT_THRESHOLD, "int", 5, (3, 50))
settings.define(ADDRESS_LOCKOUT_THRESHOLD, "int", 20, (5, 1000))
settings.define(LOCKOUT_MINUTES, "int", 15, (1, 1440))


def name_key(username):
    """The account name as counted: the same for a known and an unknown account."""
    name = (username if isinstance(username, str) else "").strip().lower()
    # a lone surrogate and NUL (which PostgreSQL text refuses) are kept as escapes, so the key can be stored
    return name.encode("utf-8", "backslashreplace").decode("utf-8").replace("\x00", "\\x00")[:64]


def address_key(address):
    """The address as counted: an IPv6 client holds a whole /64, so its /64 is counted as one address."""
    if address is None:
        return None
    try:
        addr = ipaddress.ip_address(str(address))
    except ValueError:
        return str(address)
    if addr.version == 6:
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return str(addr)


def serialise(conn, username, address):
    """Hold the count of this name, then of this address, until the transaction ends.

    PostgreSQL only: on SQLite the write lock taken at BEGIN IMMEDIATE already serialises.
    """
    if conn.dialect.name != "postgresql":
        return
    for key in (f"name:{name_key(username)}", f"address:{address_key(address)}"):
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": "ucm-console:sign-in:" + key})


def _locked_for(conn, column, value, threshold, window, now):
    """Seconds left on the lock, 0 when not locked; the lock ends when the threshold-th failure ages out."""
    times = conn.execute(
        text(f"SELECT at FROM sign_in_failures WHERE {column} = :v AND at > :since ORDER BY at DESC"),
        {"v": value, "since": now - window},
    ).scalars().all()
    if len(times) < threshold:
        return 0
    return max(1, times[threshold - 1] + window - now)


def locked_seconds(conn, username, address):
    """Seconds before this account name or this address may try again, 0 when either may."""
    now = clock.now()
    window = settings.get(LOCKOUT_MINUTES) * 60
    by_name = _locked_for(conn, "username", name_key(username), settings.get(LOCKOUT_THRESHOLD), window, now)
    by_address = 0
    if address is not None:
        by_address = _locked_for(conn, "address", address_key(address), settings.get(ADDRESS_LOCKOUT_THRESHOLD),
                                 window, now)
    return max(by_name, by_address)


def record_failure(conn, username, address):
    """Count one failure; return its id."""
    now = clock.now()
    window = settings.get(LOCKOUT_MINUTES) * 60
    conn.execute(text("DELETE FROM sign_in_failures WHERE at <= :old"), {"old": now - max(window, 86400)})
    return conn.execute(
        text("INSERT INTO sign_in_failures (username, address, at) VALUES (:u, :a, :t) RETURNING id"),
        {"u": name_key(username), "a": address_key(address), "t": now},
    ).scalar_one()


def withdraw_failure(conn, failure_id):
    """Take back one failure counted ahead of a check that then succeeded."""
    conn.execute(text("DELETE FROM sign_in_failures WHERE id = :i"), {"i": failure_id})


def has_failure(conn, failure_id):
    return conn.execute(text("SELECT 1 FROM sign_in_failures WHERE id = :i"), {"i": failure_id}).first() is not None


def clear_failures(conn, username):
    conn.execute(text("DELETE FROM sign_in_failures WHERE username = :u"), {"u": name_key(username)})


def rate_limited_seconds(conn, address):
    """Count this attempt; seconds to wait when the address went over the limit, else 0."""
    now = clock.now()
    key = address_key(address)
    conn.execute(text("DELETE FROM sign_in_attempts WHERE at <= :old"), {"old": now - RATE_WINDOW})
    if key is None:
        recent = conn.execute(text("SELECT at FROM sign_in_attempts WHERE address IS NULL ORDER BY at DESC")
                              ).scalars().all()
    else:
        recent = conn.execute(text("SELECT at FROM sign_in_attempts WHERE address = :a ORDER BY at DESC"),
                              {"a": key}).scalars().all()
    if len(recent) >= RATE_LIMIT:
        return max(1, recent[RATE_LIMIT - 1] + RATE_WINDOW - now)
    conn.execute(text("INSERT INTO sign_in_attempts (address, at) VALUES (:a, :t)"), {"a": key, "t": now})
    return 0
