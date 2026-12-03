"""Numbered migrations (migrations/NNN_name.py), each applied once, in one transaction, on both engines."""
import datetime
import importlib.util
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_FILE = re.compile(r"^(\d{3})_([a-z0-9_]+)\.py$")
# one advisory lock id for every console migrator of a PostgreSQL database
_PG_LOCK = 0x55434D43

CREATE_TABLE = (
    "CREATE TABLE IF NOT EXISTS _migrations ("
    "version INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL, applied_at VARCHAR(40) NOT NULL)"
)


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    upgrade: object


class Op:
    """What a migration receives: execute() runs one statement inside the migration's transaction."""

    def __init__(self, conn, version, on_statement):
        self.conn = conn
        self.dialect = conn.dialect.name
        self._version = version
        self._on_statement = on_statement
        self._count = 0

    def execute(self, sql, params=None):
        result = self.conn.execute(text(sql), params or {})
        self.tick()
        return result

    def tick(self):
        self._count += 1
        if self._on_statement is not None:
            self._on_statement(self._version, self._count)


def discover(directory=MIGRATIONS_DIR):
    found = {}
    for path in sorted(Path(directory).glob("*.py")):
        m = _FILE.match(path.name)
        if not m:
            continue
        version = int(m.group(1))
        if version in found:
            raise RuntimeError(f"two migrations carry the number {version:03d}")
        spec = importlib.util.spec_from_file_location(f"ucm_console.migrations.m{version:03d}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        found[version] = Migration(version, m.group(2), module.upgrade)
    return [found[v] for v in sorted(found)]


def _lock(conn):
    if conn.dialect.name == "postgresql":
        conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _PG_LOCK})


def run_migrations(engine, migrations=None, on_statement=None):
    """Apply what is missing; return the versions applied by this call."""
    migrations = discover() if migrations is None else migrations
    with engine.connect().execution_options(sqlite_immediate=True) as conn:
        with conn.begin():
            _lock(conn)
            Op(conn, None, on_statement).execute(CREATE_TABLE)
    applied = []
    for migration in migrations:
        with engine.connect().execution_options(sqlite_immediate=True) as conn:
            with conn.begin():
                _lock(conn)
                done = conn.execute(
                    text("SELECT 1 FROM _migrations WHERE version = :v"), {"v": migration.version}
                ).first()
                if done:
                    continue
                op = Op(conn, migration.version, on_statement)
                migration.upgrade(op)
                op.execute(
                    "INSERT INTO _migrations (version, name, applied_at) VALUES (:v, :n, :t)",
                    {
                        "v": migration.version,
                        "n": migration.name,
                        "t": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
                    },
                )
        applied.append(migration.version)
    return applied


def upgrade(engine, on_statement=None):
    """Migrations, then the record of the sealed columns that the code declares."""
    from . import crypto

    applied = run_migrations(engine, on_statement=on_statement)
    crypto.record_registry(engine)
    return applied
