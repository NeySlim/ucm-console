"""Daily aggregates: the seconds of the day found available, unavailable or not read, for a time-weighted availability."""


def upgrade(op):
    # each written poll adds the time since the instance's previous one (at most twice the backoff cap) to one class
    for column in ("available_seconds", "unavailable_seconds", "unread_seconds"):
        op.execute(f"ALTER TABLE daily_aggregates ADD COLUMN {column} BIGINT NOT NULL DEFAULT 0")
