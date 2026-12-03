"""Daily aggregates: per instance and UTC day, numbers, booleans and verdicts only (no text from an instance)."""


def upgrade(op):
    # day is 'YYYY-MM-DD' (UTC); last_poll_at (epoch seconds) is the poll counted last, so a replay counts nothing;
    # the booleans are 0/1, null when unread; one worst verdict per dimension over the day
    op.execute(
        "CREATE TABLE IF NOT EXISTS daily_aggregates ("
        "instance_id INTEGER NOT NULL REFERENCES instances (id) ON DELETE CASCADE, "
        "day VARCHAR(10) NOT NULL, polls INTEGER NOT NULL DEFAULT 0, answers INTEGER NOT NULL DEFAULT 0, "
        "last_poll_at BIGINT NOT NULL DEFAULT 0, version VARCHAR(40), on_current_version INTEGER, "
        "backup_age_hours INTEGER, backup_in_objective INTEGER, objective_hours INTEGER, "
        "availability VARCHAR(10), expiry VARCHAR(10), revocation VARCHAR(10), backup VARCHAR(10), "
        "version_verdict VARCHAR(10), compliance VARCHAR(10), link VARCHAR(10), "
        "PRIMARY KEY (instance_id, day))"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_daily_aggregates_day ON daily_aggregates (day)")
