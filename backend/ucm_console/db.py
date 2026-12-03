"""Database engine on SQLite or PostgreSQL, shared by the app and the commands."""
from flask import current_app, g
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session

ENGINE_KEY = "ucm_console.engine"


class Base(DeclarativeBase):
    """Declarative base for the models of every lot."""


def normalise_url(url):
    u = make_url(url)
    if u.drivername in ("postgresql", "postgres"):
        u = u.set(drivername="postgresql+psycopg")
    return u


def make_engine(url):
    # hide_parameters: a bound value (a sealed secret, a password hash) never reaches an error or a log
    u = normalise_url(url)
    if u.get_backend_name() != "sqlite":
        return create_engine(u, pool_pre_ping=True, hide_parameters=True)

    engine = create_engine(u, connect_args={"timeout": 30}, hide_parameters=True)

    # pysqlite commits before DDL by itself: BEGIN is ours, so a migration is one transaction
    @event.listens_for(engine, "connect")
    def _connect(dbapi_conn, _record):
        dbapi_conn.isolation_level = None
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    @event.listens_for(engine, "begin")
    def _begin(conn):
        immediate = conn.get_execution_options().get("sqlite_immediate")
        conn.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")

    return engine


def engine_of(app):
    return app.extensions[ENGINE_KEY]


def engine():
    return engine_of(current_app)


def session():
    """A Session for the current request, closed at its end."""
    if "db_session" not in g:
        g.db_session = Session(engine())
    return g.db_session


def close_session(_exc=None):
    s = g.pop("db_session", None)
    if s is not None:
        s.close()
