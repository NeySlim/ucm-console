"""Fixtures: a fresh database and a migrated console app per test, on SQLite or PostgreSQL."""
import os

import pytest

from ucm_console import create_app, crypto, db, migrate
from ucm_console.config import Config

from .database import fresh_database_url


@pytest.fixture(autouse=True)
def _no_console_environment(monkeypatch):
    # a test never reads the settings of an installed console
    for name in list(os.environ):
        if name.startswith("CONSOLE_") and name != "CONSOLE_TEST_PG_URL":
            monkeypatch.delenv(name)


def make_config(tmp_path, database_url, key=None, **overrides):
    values = dict(
        data_dir=tmp_path / "data",
        database_url=database_url,
        key=key,
        key_source="env" if key else None,
        frontend_dist=tmp_path / "dist",
    )
    values.update(overrides)
    return Config(**values)


@pytest.fixture
def db_url(tmp_path):
    with fresh_database_url(tmp_path) as url:
        yield url


@pytest.fixture
def console_key():
    return crypto.generate_key()


@pytest.fixture
def config(tmp_path, db_url, console_key):
    return make_config(tmp_path, db_url, key=console_key)


@pytest.fixture
def app(config):
    application = create_app(config)
    migrate.upgrade(db.engine_of(application))
    yield application
    db.engine_of(application).dispose()


@pytest.fixture
def client(app):
    return app.test_client()
