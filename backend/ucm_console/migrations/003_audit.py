"""The chained audit log and the head of its chain."""

GENESIS = "0" * 64


def upgrade(op):
    rank = "BIGINT" if op.dialect == "postgresql" else "INTEGER"
    op.execute(
        "CREATE TABLE IF NOT EXISTS audit_log ("
        f"rank {rank} PRIMARY KEY, occurred_at VARCHAR(24) NOT NULL, actor VARCHAR(100) NOT NULL, "
        "role VARCHAR(40), address VARCHAR(64), user_agent VARCHAR(256), action VARCHAR(64) NOT NULL, "
        "result VARCHAR(16) NOT NULL, instance_id VARCHAR(64), instance_name VARCHAR(200), details TEXT, "
        "prev_hash VARCHAR(64) NOT NULL, hash VARCHAR(64) NOT NULL)"
    )
    for column in ("occurred_at", "actor", "action", "instance_id"):
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_audit_log_{column} ON audit_log ({column})")
    # one row: the last rank and hash; every writer locks it, so writers queue on both engines
    op.execute(
        f"CREATE TABLE IF NOT EXISTS audit_head (id INTEGER PRIMARY KEY, rank {rank} NOT NULL, "
        "hash VARCHAR(64) NOT NULL)"
    )
    op.execute(
        "INSERT INTO audit_head (id, rank, hash) SELECT 1, 0, :g "
        "WHERE NOT EXISTS (SELECT 1 FROM audit_head WHERE id = 1)",
        {"g": GENESIS},
    )
