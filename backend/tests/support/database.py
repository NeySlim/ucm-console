"""A fresh database per test: a SQLite file, or a PostgreSQL schema when CONSOLE_TEST_PG_URL is set."""
import os
import uuid
from contextlib import contextmanager

from sqlalchemy import inspect, text

from ucm_console.db import make_engine, normalise_url

PG_ENV = "CONSOLE_TEST_PG_URL"


def on_postgres():
    return bool(os.environ.get(PG_ENV))


@contextmanager
def fresh_database_url(tmp_path, name="console"):
    """Yield the URL of an empty database; a PostgreSQL schema is dropped at the exit."""
    pg = os.environ.get(PG_ENV)
    if not pg:
        yield f"sqlite:///{tmp_path}/{name}.db"
        return
    schema = "t_" + uuid.uuid4().hex[:16]
    admin = make_engine(pg)
    try:
        with admin.begin() as conn:
            conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        url = normalise_url(pg).update_query_dict({"options": f"-c search_path={schema}"})
        yield url.render_as_string(hide_password=False)
    finally:
        with admin.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        admin.dispose()


def snapshot(engine, keep_times=False):
    """Schema and rows of every table, comparable between two databases of the same engine."""
    times = {"applied_at", "updated_at"}
    out = {}
    with engine.connect() as conn:
        insp = inspect(conn)
        for table in sorted(insp.get_table_names()):
            columns = insp.get_columns(table)
            names = [c["name"] for c in columns]
            kept = [n for n in names if keep_times or n not in times]
            rows = conn.execute(
                text("SELECT " + ", ".join(f'"{n}"' for n in kept) + f' FROM "{table}"')
            ).all() if kept else []
            out[table] = {
                "columns": [(c["name"], str(c["type"]).upper(), bool(c["nullable"])) for c in columns],
                "pk": insp.get_pk_constraint(table)["constrained_columns"],
                "indexes": sorted(
                    (i["name"], tuple(i["column_names"]), bool(i["unique"])) for i in insp.get_indexes(table)
                ),
                "rows": sorted(tuple(str(v) for v in r) for r in rows),
            }
    return out
