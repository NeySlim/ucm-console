"""Backup objectives: the strictest label wins, a default, env:production preset; changed by an admin with a code."""
import threading
import time

import pytest
from sqlalchemy import text

from tests.support import audit as journal
from tests.support.database import on_postgres
from tests.support.inventory import sign_in_admin
from tests.support.posture import NOW, data, fleet_states, iso, put_state, scoped_viewer
from ucm_console import db
from ucm_console.collector.scheduler import PERIOD
from ucm_console.posture import objectives


@pytest.fixture
def admin(auth, fleet):
    auth.clock.t = NOW
    # each fresh code moves the clock: the states written at NOW stay fresh for the test
    auth.set(PERIOD, 3600)
    fleet_states(fleet)
    return sign_in_admin(auth)


def _objective(browser, ident):
    rows = {r["instance_id"]: r for r in browser.get("/api/v1/posture/backups").get_json()["data"]["backups"]}
    return rows[ident]["objective"]


def _put(admin, body):
    return admin.browser.put("/api/v1/objectives", json=body, headers=admin.code())


def test_production_preset(admin):
    assert admin.browser.get("/api/v1/objectives").get_json()["data"] == {
        "default_hours": 168, "objectives": [{"label": "env:production", "backup_max_age_hours": 24}]}
    assert _objective(admin.browser, 1) == {"backup_max_age_hours": 24, "label": "env:production"}


def test_default_objective(admin):
    # echo-bare carries no label, charlie-lab one without an objective
    assert _objective(admin.browser, 5) == {"backup_max_age_hours": 168, "label": None}
    assert _objective(admin.browser, 3) == {"backup_max_age_hours": 168, "label": None}
    assert _put(admin, {"default_hours": 48, "objectives": []}).status_code == 200
    assert _objective(admin.browser, 5) == {"backup_max_age_hours": 48, "label": None}
    assert _objective(admin.browser, 1) == {"backup_max_age_hours": 48, "label": None}


def test_strictest_label_wins(admin):
    resp = _put(admin, {"default_hours": 168, "objectives": [
        {"label": "env:production", "backup_max_age_hours": 24}, {"label": "client:acme", "backup_max_age_hours": 12},
        {"label": "env:staging", "backup_max_age_hours": 72}]})
    assert resp.status_code == 200, resp.get_json()
    # bravo-prod carries env:production and client:acme; delta-staging client:acme and env:staging
    assert _objective(admin.browser, 2) == {"backup_max_age_hours": 12, "label": "client:acme"}
    assert _objective(admin.browser, 4) == {"backup_max_age_hours": 12, "label": "client:acme"}
    assert _objective(admin.browser, 1) == {"backup_max_age_hours": 24, "label": "env:production"}
    # an archive of 20 hours: within 24, beyond 12
    for ident in (1, 2):
        put_state(admin.env.app, ident, answer=data(**{"backup.last_archive_at": iso(NOW - 20 * 3600)}))
    verdicts = {r["instance_id"]: r["verdict"]
                for r in admin.browser.get("/api/v1/posture/backups").get_json()["data"]["backups"]}
    assert (verdicts[1], verdicts[2]) == ("ok", "watch")


def test_change_needs_admin_fresh_code_and_audit(admin, auth):
    body = {"default_hours": 72, "objectives": [{"label": "ENV:Production", "backup_max_age_hours": 6}]}
    operator = scoped_viewer(auth, "olga", ["env:production"], role="fleet_operator")
    assert operator.put("/api/v1/objectives", json=body).status_code == 403
    resp = admin.browser.put("/api/v1/objectives", json=body)
    assert resp.status_code == 403 and resp.get_json()["error"]["code"] == "fresh_code_required"
    resp = admin.browser.put("/api/v1/objectives", json=body, headers={"X-Fresh-Code": "000000"})
    assert resp.status_code == 403
    assert admin.browser.get("/api/v1/objectives").get_json()["data"]["default_hours"] == 168

    resp = _put(admin, body)
    assert resp.status_code == 200
    after = {"default_hours": 72, "objectives": [{"label": "env:production", "backup_max_age_hours": 6}]}
    assert resp.get_json()["data"] == after
    entry = journal.entries(admin.env.app)[-1]
    assert (entry["action"], entry["result"]) == ("objectives_changed", "ok")
    assert entry["details"] == {"before": {"default_hours": 168, "objectives": [
        {"label": "env:production", "backup_max_age_hours": 24}]}, "after": after}

    for bad in ({"default_hours": 0, "objectives": []}, {"default_hours": 24},
                {"default_hours": 24, "objectives": [{"label": "a:b:c", "backup_max_age_hours": 1}]},
                {"default_hours": 24, "objectives": [{"label": "x", "backup_max_age_hours": 2},
                                                     {"label": "X", "backup_max_age_hours": 3}]},
                {"default_hours": True, "objectives": []}):
        resp = _put(admin, bad)
        assert resp.status_code == 400, bad
        assert journal.entries(admin.env.app)[-1]["result"] == "refused"
    assert admin.browser.get("/api/v1/objectives").get_json()["data"] == after


def test_lowered_objective_changes_the_verdict_at_next_read(admin):
    put_state(admin.env.app, 3, answer=data(**{"backup.last_archive_at": iso(NOW - 30 * 3600)}))
    read = lambda: admin.browser.get("/api/v1/posture/instances/3").get_json()["data"]["dimensions"]["backup"]  # noqa
    assert read()["verdict"] == "ok"
    assert _put(admin, {"default_hours": 168, "objectives": [
        {"label": "env:production", "backup_max_age_hours": 24},
        {"label": "env:lab", "backup_max_age_hours": 24}]}).status_code == 200
    found = read()
    assert (found["verdict"], found["code"]) == ("watch", "backup_too_old")
    assert found["params"]["objective_hours"] == 24 and found["params"]["age_hours"] == 30


def test_label_rename_and_delete_follow_the_objectives(admin):
    app = admin.env.app
    assert admin.browser.patch("/api/v1/labels/env:production", json={"name": "env:prod"},
                               headers=admin.code()).status_code == 200
    assert admin.browser.get("/api/v1/objectives").get_json()["data"]["objectives"] == [
        {"label": "env:prod", "backup_max_age_hours": 24}]
    resp = admin.browser.delete("/api/v1/labels/env:prod", headers=admin.code())
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "label_in_use"
    with db.engine_of(app).connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM objectives WHERE kind = 'default'")).scalar_one() == 1


def test_viewer_sees_the_objectives_of_its_labels(admin, auth):
    assert _put(admin, {"default_hours": 168, "objectives": [
        {"label": "env:production", "backup_max_age_hours": 24},
        {"label": "env:lab", "backup_max_age_hours": 48}]}).status_code == 200
    viewer = scoped_viewer(auth, "vera", ["env:lab"])
    assert viewer.get("/api/v1/objectives").get_json()["data"] == {
        "default_hours": 168, "objectives": [{"label": "env:lab", "backup_max_age_hours": 48}]}


def _someone_waits_on_a_lock(app, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with db.engine_of(app).connect() as conn:
            if conn.execute(text("SELECT COUNT(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                                 "AND datname = current_database()")).scalar_one():
                return True
        time.sleep(0.05)
    return False


@pytest.mark.skipif(not on_postgres(), reason="PostgreSQL only: SQLite serialises every writer")
def test_two_changes_at_once_never_merge_their_tables(admin, auth, monkeypatch):
    app = admin.env.app
    other = sign_in_admin(auth, "erin")
    fresh = other.code()
    second = {"default_hours": 48, "objectives": [{"label": "env:lab", "backup_max_age_hours": 12}]}
    original = objectives.write
    seen = {}

    def put_second():
        seen["put"] = other.browser.put("/api/v1/objectives", json=second, headers=fresh)

    def write_then_let_the_second_in(conn, table, now):
        original(conn, table, now)
        if "writer" not in seen:
            # the first change has written, not committed: the second one runs now
            seen["writer"] = threading.Thread(target=put_second)
            seen["writer"].start()
            seen["waited"] = _someone_waits_on_a_lock(app)

    monkeypatch.setattr(objectives, "write", write_then_let_the_second_in)
    first = _put(admin, {"default_hours": 72, "objectives": [{"label": "env:production", "backup_max_age_hours": 6}]})
    seen["writer"].join(30)
    assert seen["waited"] is True
    assert first.status_code == 200, first.get_json()
    assert seen["put"].status_code == 200, seen["put"].get_json()
    # the later change replaced the whole table: nothing of the first one is left
    assert admin.browser.get("/api/v1/objectives").get_json()["data"] == second
    with db.engine_of(app).connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM objectives")).scalar_one() == 2


def _preview(browser, body):
    return browser.post("/api/v1/objectives/preview", json=body)


def test_preview_counts_the_verdicts_that_would_change(admin, auth):
    app = admin.env.app
    # alpha-prod 20 h old, bravo-prod 30 h, charlie-lab 30 h; delta-staging failed, echo-bare never answered
    put_state(app, 1, answer=data(**{"backup.last_archive_at": iso(NOW - 20 * 3600)}))
    put_state(app, 2, answer=data(**{"backup.last_archive_at": iso(NOW - 30 * 3600)}))
    put_state(app, 3, answer=data(**{"backup.last_archive_at": iso(NOW - 30 * 3600)}))
    put_state(app, 4, answer=data(**{"backup.last_outcome": "failed"}))
    put_state(app, 5, state="down", answered=False)
    before = len(journal.entries(app))
    resp = _preview(admin.browser, {"default_hours": 24, "objectives": [
        {"label": "env:production", "backup_max_age_hours": 12}]})
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()["data"]
    # alpha-prod turns late at 12 h, charlie-lab at the default 24 h; bravo-prod is late already
    assert body["count"] == 2
    assert body["instances"] == [
        {"instance_id": 1, "name": "alpha-prod", "before": "ok", "after": "watch"},
        {"instance_id": 3, "name": "charlie-lab", "before": "ok", "after": "watch"}]
    # nothing written, nothing audited
    assert admin.browser.get("/api/v1/objectives").get_json()["data"]["default_hours"] == 168
    assert len(journal.entries(app)) == before
    # production raised to 48 h: bravo-prod returns to order
    assert _preview(admin.browser, {"default_hours": 168, "objectives": [
        {"label": "env:production", "backup_max_age_hours": 48}]}).get_json()["data"]["count"] == 1


def test_preview_is_for_an_admin_and_checks_the_body(admin, auth):
    body = {"default_hours": 24, "objectives": []}
    operator = scoped_viewer(auth, "olga", ["env:production"], role="fleet_operator")
    assert _preview(operator, body).status_code == 403
    resp = _preview(admin.browser, {"default_hours": 0, "objectives": []})
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "invalid_objectives"
    resp = _preview(admin.browser, {"default_hours": 24, "objectives": [{"label": "a:b:c", "backup_max_age_hours": 1}]})
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "invalid_label"
