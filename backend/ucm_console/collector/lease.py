"""One active collector: a lease row in the database, held by a random token and renewed before it ends.

The lease clock is the database server's on PostgreSQL, read inside the lease's own statements, so two hosts whose
clocks disagree never hold it together; on SQLite, whose file only processes of one host share, it is the host's.
"""
import logging
import secrets
import socket
import time

from sqlalchemy import text

from ..safe_text import clean

log = logging.getLogger(__name__)

NAME = "collector"
DEFAULT_TTL = 30.0
_PG_NOW = "CAST(FLOOR(EXTRACT(EPOCH FROM clock_timestamp()) * 1000) AS BIGINT)"


class LeaseLost(RuntimeError):
    """The token no longer holds a live lease: nothing is written, the pass stops."""


def host_now_ms():
    return int(time.time() * 1000)


def _now(conn):
    """(SQL expression, parameters) of the lease clock, in milliseconds, for this connection."""
    if conn.dialect.name == "postgresql":
        return _PG_NOW, {}
    return ":lease_now", {"lease_now": host_now_ms()}


def database_now_ms(conn):
    sql, params = _now(conn)
    return int(conn.execute(text(f"SELECT {sql}"), params).scalar_one())


def _transaction(engine):
    return engine.connect().execution_options(sqlite_immediate=True)


class Lease:
    def __init__(self, engine, ttl=DEFAULT_TTL, name=NAME, token=None):
        self.engine = engine
        self.ttl_ms = int(ttl * 1000)
        self.name = name
        self.token = token or secrets.token_hex(16)
        self.host = clean(socket.gethostname(), 200)
        self._used = False

    def acquire(self, round_kept_up=False):
        """Take the lease when it is free or ended, or renew it when this token holds it; True if held now.

        `round_kept_up`: the holder dispatched every due instance, so the last round moves on."""
        with _transaction(self.engine) as conn, conn.begin():
            now = database_now_ms(conn)
            held = conn.execute(text(
                "SELECT 1 FROM collector_lease WHERE name = :n AND holder = :t AND expires_at > :now"),
                {"n": self.name, "t": self.token, "now": now}).first()
            # a new token at each take, the same at each renewal: a poll started under a lost lease never writes
            token = self.token if held or not self._used else secrets.token_hex(16)
            params = {"n": self.name, "t": token, "h": self.host, "now": now, "exp": now + self.ttl_ms,
                      "round": now if round_kept_up else None}
            # one statement: a second candidate waits on the row and finds it taken
            taken = conn.execute(text(
                "INSERT INTO collector_lease (name, holder, host, acquired_at, renewed_at, expires_at, last_round_at) "
                "VALUES (:n, :t, :h, :now, :now, :exp, :now) "
                "ON CONFLICT (name) DO UPDATE SET holder = excluded.holder, host = excluded.host, "
                "renewed_at = excluded.renewed_at, expires_at = excluded.expires_at, "
                "acquired_at = CASE WHEN collector_lease.holder = excluded.holder "
                "THEN collector_lease.acquired_at ELSE excluded.acquired_at END, "
                "last_round_at = CASE WHEN collector_lease.holder <> excluded.holder THEN excluded.last_round_at "
                "ELSE COALESCE(:round, collector_lease.last_round_at) END "
                "WHERE collector_lease.holder = excluded.holder OR collector_lease.expires_at <= :now"
            ), params).rowcount
        self._used = True
        if taken == 1:
            self.token = token
        return taken == 1

    def guard(self, conn, token=None):
        """Inside a write transaction: raise LeaseLost unless `token` (the current one by default) holds a lease
        not yet ended.

        On PostgreSQL the row is locked FOR SHARE, so no takeover commits before this transaction does."""
        sql, params = _now(conn)
        lock = " FOR SHARE" if conn.dialect.name == "postgresql" else ""
        held = conn.execute(text(
            f"SELECT 1 FROM collector_lease WHERE name = :n AND holder = :t AND expires_at > {sql}{lock}"),
            {"n": self.name, "t": token or self.token, **params}).first()
        if held is None:
            raise LeaseLost("the collector lease is held by another process or has ended")

    def release(self):
        try:
            with _transaction(self.engine) as conn, conn.begin():
                conn.execute(text("UPDATE collector_lease SET expires_at = 0 WHERE name = :n AND holder = :t"),
                             {"n": self.name, "t": self.token})
        except Exception as exc:  # the lease ends by itself anyway
            log.warning("collector lease not released: %s", type(exc).__name__)


def status(conn, name=NAME):
    """The lease row and the lease clock now, or None without a row."""
    row = conn.execute(text("SELECT holder, host, renewed_at, expires_at, last_round_at FROM collector_lease "
                            "WHERE name = :n"), {"n": name}).mappings().first()
    if row is None:
        return None
    return {**dict(row), "now": database_now_ms(conn)}
