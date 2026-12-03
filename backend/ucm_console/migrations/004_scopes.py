"""The scope of each operator: the whole fleet, instances carrying a label, or a list of instances."""


def upgrade(op):
    # one row per value (kind 'all' has one row with an empty value); an operator has one kind at a time
    op.execute(
        "CREATE TABLE IF NOT EXISTS operator_scopes ("
        "operator_id INTEGER NOT NULL REFERENCES operators (id) ON DELETE CASCADE, "
        "kind VARCHAR(16) NOT NULL, value VARCHAR(64) NOT NULL DEFAULT '', "
        "PRIMARY KEY (operator_id, kind, value))"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_operator_scopes_value ON operator_scopes (kind, value)")
