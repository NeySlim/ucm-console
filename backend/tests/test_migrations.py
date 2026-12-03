import pytest
from sqlalchemy import text

from tests.support.database import fresh_database_url, snapshot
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
