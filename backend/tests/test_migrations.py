import threading
import time

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from tests.support.database import fresh_database_url, on_postgres, snapshot
from ucm_console import migrate
from ucm_console.db import make_engine


ALL = [m.version for m in migrate.discover()]
assert ALL[:3] == [1, 2, 3], ALL


class Interrupted(Exception):
    pass


def _versions(engine):
    with engine.connect() as conn:
        return [r[0] for r in conn.execute(text("SELECT version FROM _migrations ORDER BY version"))]


def test_fresh_start(db_url):
    engine = make_engine(db_url)
    try:
        assert migrate.upgrade(engine) == ALL
        snap = snapshot(engine)
        assert {"_migrations", "settings", "sealed_columns"} <= set(snap)
        assert {"operators", "sessions", "backup_codes", "sign_in_failures", "sign_in_attempts"} <= set(snap)
        assert "audit_log" in snap
        assert [c[0] for c in snap["settings"]["columns"]] == ["key", "value", "updated_at"]
        assert snap["settings"]["pk"] == ["key"]
        assert sorted(snap["sealed_columns"]["pk"]) == ["column_name", "table_name"]
        assert snap["settings"]["rows"] == []
        assert _versions(engine) == ALL
    finally:
        engine.dispose()


def test_replay_changes_nothing(db_url):
    engine = make_engine(db_url)
    try:
        migrate.upgrade(engine)
        before = snapshot(engine, keep_times=True)
        assert migrate.upgrade(engine) == []
        assert snapshot(engine, keep_times=True) == before
    finally:
        engine.dispose()


def test_interrupted_then_resumed(tmp_path):
    with fresh_database_url(tmp_path, "reference") as url:
        engine = make_engine(url)
        counted = []
        migrate.upgrade(engine, on_statement=lambda version, n: counted.append((version, n)))
        reference = snapshot(engine)
        engine.dispose()
    assert len(counted) >= 3, counted

    # the base as it stands before each migration
    before = {}
    for i, m in enumerate(migrate.discover()):
        with fresh_database_url(tmp_path, f"before{m.version}") as url:
            engine = make_engine(url)
            migrate.run_migrations(engine, migrate.discover()[:i])
            before[m.version] = snapshot(engine)
            engine.dispose()

    for cut in range(1, len(counted) + 1):
        calls = []

        def stop_after(version, n, cut=cut, calls=calls):
            calls.append((version, n))
            if len(calls) == cut:
                raise Interrupted

        with fresh_database_url(tmp_path, f"cut{cut}") as url:
            engine = make_engine(url)
            try:
                with pytest.raises(Interrupted):
                    migrate.upgrade(engine, on_statement=stop_after)
                # an interrupted migration is never recorded as applied
                if calls[-1][0] is not None:
                    with engine.connect() as conn:
                        has_table = engine.dialect.has_table(conn, "_migrations")
                    assert not has_table or calls[-1][0] not in _versions(engine)
                    # and its statements are rolled back with it: one transaction per migration
                    assert snapshot(engine) == before[calls[-1][0]]
                migrate.upgrade(engine)
                assert snapshot(engine) == reference, f"interrupted after statement {cut}"
            finally:
                engine.dispose()


@pytest.mark.skipif(not on_postgres(), reason="the advisory lock is PostgreSQL's")
def test_two_migrators_at_once(tmp_path):
    with fresh_database_url(tmp_path, "race") as url:
        second_url = make_url(url).update_query_dict({"application_name": "console_migrator_b"})
        first, second = make_engine(url), make_engine(second_url.render_as_string(hide_password=False))
        b_started = threading.Event()
        results, errors = {}, {}

        def b_is_waiting():
            # the second migrator is blocked on a lock, whichever: the advisory one or a table's
            with first.connect() as watch:
                return watch.execute(text(
                    "SELECT 1 FROM pg_stat_activity WHERE application_name = 'console_migrator_b' "
                    "AND wait_event_type = 'Lock'")).first() is not None

        def hold(version, n):
            # the first migrator stays inside migration 001 until the second one waits behind it
            if version == ALL[0] and n == 1:
                b_started.set()
                deadline = time.monotonic() + 10
                while not b_is_waiting() and time.monotonic() < deadline:
                    time.sleep(0.05)

        def run(name, engine, on_statement=None):
            try:
                results[name] = migrate.run_migrations(engine, on_statement=on_statement)
            except Exception as exc:
                errors[name] = exc

        a = threading.Thread(target=run, args=("a", first, hold))
        a.start()
        assert b_started.wait(10)
        b = threading.Thread(target=run, args=("b", second))
        b.start()
        a.join(30)
        b.join(30)
        try:
            assert errors == {}
            assert sorted(results["a"] + results["b"]) == ALL
            assert _versions(first) == ALL
        finally:
            first.dispose()
            second.dispose()
