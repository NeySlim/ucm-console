"""Backup objectives: the strictest label wins, a default, env:production preset; changed by an admin with a code."""
import pytest
from sqlalchemy import text

from tests.support import audit as journal
from tests.support.inventory import sign_in_admin
from tests.support.posture import NOW, data, fleet_states, iso, put_state, scoped_viewer
from ucm_console import db
from ucm_console.collector.scheduler import PERIOD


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
