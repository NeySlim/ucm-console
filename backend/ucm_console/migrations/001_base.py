"""Settings and the registry of sealed columns."""


def upgrade(op):
    op.execute(
        "CREATE TABLE IF NOT EXISTS settings ("
        "key VARCHAR(100) PRIMARY KEY, value TEXT NOT NULL, updated_at VARCHAR(40) NOT NULL)"
    )
    # every column that holds a value sealed under the console key; read at start and by rotate-key
    op.execute(
        "CREATE TABLE IF NOT EXISTS sealed_columns ("
        "table_name VARCHAR(63) NOT NULL, column_name VARCHAR(63) NOT NULL, "
        "PRIMARY KEY (table_name, column_name))"
    )
