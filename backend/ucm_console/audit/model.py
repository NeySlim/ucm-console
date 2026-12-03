"""Tables of the audit log (migration 003), for queries built with SQLAlchemy Core."""
from sqlalchemy import BigInteger, Column, Integer, MetaData, String, Table, Text

metadata = MetaData()

audit_log = Table(
    "audit_log", metadata,
    Column("rank", BigInteger, primary_key=True, autoincrement=False),
    Column("occurred_at", String(24), nullable=False),
    Column("actor", String(100), nullable=False),
    Column("role", String(40)),
    Column("address", String(64)),
    Column("user_agent", String(256)),
    Column("action", String(64), nullable=False),
    Column("result", String(16), nullable=False),
    Column("instance_id", String(64)),
    Column("instance_name", String(200)),
    Column("details", Text),
    Column("prev_hash", String(64), nullable=False),
    Column("hash", String(64), nullable=False),
)

audit_head = Table(
    "audit_head", metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("rank", BigInteger, nullable=False),
    Column("hash", String(64), nullable=False),
)
