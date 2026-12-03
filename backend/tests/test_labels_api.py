"""Labels: key:value or one word; one a scope or an objective uses is never deleted; a rename follows everywhere."""
import threading
import time

import pytest
from sqlalchemy import text

from tests.support import audit as journal
from tests.support.database import on_postgres
from tests.support.inventory import sign_in_admin
from ucm_console import db
from ucm_console.inventory import labels as label_store

pytest_plugins = ("tests.support.loopback", "tests.support.inventory")


@pytest.fixture(autouse=True)
def _fleet(fleet):
    return fleet


@pytest.fixture
def objectives(app, monkeypatch):
    """A table that names labels as the objectives will, registered as they will register it."""
    with db.engine_of(app).begin() as conn:
        conn.execute(text("CREATE TABLE test_objectives (label VARCHAR(64) NOT NULL, kind VARCHAR(16) NOT NULL)"))
        conn.execute(text("INSERT INTO test_objectives (label, kind) VALUES ('env:lab', 'label'), "
                          "('env:lab', 'other')"))
    monkeypatch.setattr(label_store, "_REFERENCES", list(label_store._REFERENCES))
    label_store.register_reference("test_objectives", "label", kind="label")


def _all(app, sql, params=None):
    with db.engine_of(app).connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql), params or {})]


def test_label_forms(admin):
    b = admin.browser
    for given, stored in (("env:production", "env:production"), ("FIPS", "fips"), ("to-retire", "to-retire"),
                          ("  Client:ACME  ", "client:acme"), ("site:eu-west.1", "site:eu-west.1"),
                          ("a" * 64, "a" * 64), ("x_y:v_2", "x_y:v_2")):
        resp = b.post("/api/v1/labels", json={"name": given})
        assert resp.status_code in (201, 409), given
        assert stored in [n for (n,) in _all(admin.env.app, "SELECT name FROM labels")]
    for refused in ("", "a b", "a:b:c", ":x", "x:", "-x", "x-", "é", "a" * 65, "env:", "a/b", "a\tb", 7, None):
        resp = b.post("/api/v1/labels", json={"name": refused})
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "invalid_label", refused
    assert b.post("/api/v1/labels", json={"name": "fips"}).get_json()["error"]["code"] == "label_exists"
    # the same rule on an instance's labels
    resp = b.patch("/api/v1/instances/1", json={"labels": ["env:prod", "a:b:c"]}, headers=admin.code())
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "invalid_label"
    assert b.get("/api/v1/labels").get_json()["data"]["labels"][0] == {
        "name": "a" * 64, "instance_count": 0, "in_use": False}


def test_label_in_use_cannot_be_deleted(admin, auth, objectives):
    app = admin.env.app
    oid, _ = auth.operator("vic", role="fleet_viewer")
    assert admin.browser.put(f"/api/v1/operators/{oid}/scope", json={"kind": "labels", "values": ["client:acme"]},
                             headers=admin.code()).status_code == 200
    for name in ("client:acme", "env:lab"):
        resp = admin.browser.delete(f"/api/v1/labels/{name}", headers=admin.code())
        assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "label_in_use", name
    assert ("client:acme",) in _all(app, "SELECT name FROM labels")
    assert journal.entries(app)[-1]["result"] == "refused"
    shown = {e["name"]: e for e in admin.browser.get("/api/v1/labels").get_json()["data"]["labels"]}
    assert shown["client:acme"]["in_use"] is True and shown["env:staging"]["in_use"] is False
    # a label only instances carry goes, and they lose it
    resp = admin.browser.delete("/api/v1/labels/env:staging", headers=admin.code())
    assert resp.status_code == 200
    assert _all(app, "SELECT label FROM instance_labels WHERE instance_id = 4") == [("client:acme",)]
    assert admin.browser.delete("/api/v1/labels/env:staging", headers=admin.code()).status_code == 404


def test_rename_follows_scopes_and_objectives(admin, auth, objectives):
    app = admin.env.app
    oid, secret = auth.operator("vic", role="fleet_viewer")
    other, _ = auth.operator("wes", role="fleet_viewer")
    assert admin.browser.put(f"/api/v1/operators/{oid}/scope", json={"kind": "labels", "values": ["env:lab"]},
                             headers=admin.code()).status_code == 200
    # an operator whose scope already names the new label keeps one row of it
    assert admin.browser.put(f"/api/v1/operators/{other}/scope",
                             json={"kind": "labels", "values": ["env:lab", "env:test"]},
                             headers=admin.code()).status_code == 200
    resp = admin.browser.patch("/api/v1/labels/env:lab", json={"name": "ENV:Test"}, headers=admin.code())
    assert resp.status_code == 200 and resp.get_json()["data"] == {"name": "env:test"}
    assert _all(app, "SELECT instance_id FROM instance_labels WHERE label = 'env:test'") == [(3,)]
    assert _all(app, "SELECT value FROM operator_scopes WHERE operator_id = :o", {"o": oid}) == [("env:test",)]
    assert _all(app, "SELECT value FROM operator_scopes WHERE operator_id = :o", {"o": other}) == [("env:test",)]
    assert sorted(_all(app, "SELECT label, kind FROM test_objectives")) == [("env:lab", "other"), ("env:test", "label")]
    assert not _all(app, "SELECT name FROM labels WHERE name = 'env:lab'")
    entry = journal.entries(app)[-1]
    assert entry["action"] == "label_renamed" and entry["details"] == {
        "before": "env:lab", "after": "env:test", "widened": []}
    # the operator still sees the same instance
    viewer = auth.browser("10.0.0.9")
    auth.sign_in(viewer, "vic", secret)
    assert [i["id"] for i in viewer.get("/api/v1/instances").get_json()["data"]["instances"]] == [3]
    # onto an existing name, or from a name that does not exist
    resp = admin.browser.patch("/api/v1/labels/env:test", json={"name": "env:production"}, headers=admin.code())
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "label_exists"
    assert admin.browser.patch("/api/v1/labels/env:nowhere", json={"name": "env:x"},
                               headers=admin.code()).status_code == 404


def test_label_writes_need_console_admin(auth):
    _, secret = auth.operator("op", role="fleet_operator")
    b = auth.browser()
    auth.sign_in(b, "op", secret)
    assert b.post("/api/v1/labels", json={"name": "x"}).status_code == 403
    assert b.patch("/api/v1/labels/env:lab", json={"name": "x"}).status_code == 403
    assert b.delete("/api/v1/labels/env:lab").status_code == 403


def test_rename_and_delete_need_a_fresh_code(admin):
    app = admin.env.app
    for resp in (admin.browser.patch("/api/v1/labels/env:lab", json={"name": "env:x"}),
                 admin.browser.delete("/api/v1/labels/env:staging"),
                 admin.browser.patch("/api/v1/labels/env:lab", json={"name": "env:x"},
                                     headers={"X-Fresh-Code": "000000"})):
        assert resp.status_code == 403 and resp.get_json()["error"]["code"] == "fresh_code_required"
    assert sorted(_all(app, "SELECT name FROM labels WHERE name IN ('env:lab', 'env:staging', 'env:x')")) == [
        ("env:lab",), ("env:staging",)]
    # creating one needs none
    assert admin.browser.post("/api/v1/labels", json={"name": "env:new"}).status_code == 201


def test_a_refused_rename_leaves_the_code_unspent(admin):
    code = admin.code()
    resp = admin.browser.patch("/api/v1/labels/env:lab", json={"name": "a:b:c"}, headers=code)
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "invalid_label"
    assert admin.browser.patch("/api/v1/labels/env:lab", json={"name": "env:x"}, headers=code).status_code == 200


def test_rename_names_the_operators_whose_scope_widens(admin, auth):
    app = admin.env.app
    already, _ = auth.operator("vic", role="fleet_viewer")
    both, _ = auth.operator("wes", role="fleet_viewer")
    waiting, _ = auth.operator("xan", role="fleet_operator")
    # xan names a label no instance carries yet; once env:lab takes its name, xan sees charlie-lab
    for oid, values in ((already, ["env:lab"]), (both, ["env:lab", "env:qa"]), (waiting, ["env:qa", "fips"])):
        assert admin.browser.put(f"/api/v1/operators/{oid}/scope", json={"kind": "labels", "values": values},
                                 headers=admin.code()).status_code == 200
    resp = admin.browser.patch("/api/v1/labels/env:lab", json={"name": "env:qa"}, headers=admin.code())
    assert resp.status_code == 200
    entry = journal.entries(app)[-1]
    assert entry["action"] == "label_renamed" and entry["details"] == {
        "before": "env:lab", "after": "env:qa", "widened": [{"operator_id": waiting, "username": "xan"}]}


def test_no_scope_write_slips_between_widened_and_rename(admin, auth, monkeypatch):
    app = admin.env.app
    late, _ = auth.operator("yan", role="fleet_viewer")
    assert admin.browser.put(f"/api/v1/operators/{late}/scope", json={"kind": "labels", "values": ["fips"]},
                             headers=admin.code()).status_code == 200
    committed = threading.Event()

    def concurrent_scope_write():
        with db.engine_of(app).connect() as conn, conn.begin():
            conn.execute(text("INSERT INTO operator_scopes (operator_id, kind, value) VALUES (:o, 'labels', 'env:qa')"),
                         {"o": late})
        committed.set()

    original = label_store.widened_by_rename
    seen = {}

    def widened_then_write(conn, old, new):
        found = original(conn, old, new)
        writer = threading.Thread(target=concurrent_scope_write)
        writer.start()
        # a scope write that commits here would widen yan's scope without the entry naming yan
        seen["inside"] = committed.wait(1.0)
        seen["writer"] = writer
        return found

    monkeypatch.setattr(label_store, "widened_by_rename", widened_then_write)
    assert admin.browser.patch("/api/v1/labels/env:lab", json={"name": "env:qa"}, headers=admin.code()).status_code == 200
    seen["writer"].join(30)
    assert seen["inside"] is False
    assert committed.is_set()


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
def test_rename_and_removal_of_a_carrier_do_not_deadlock(admin, auth, monkeypatch):
    app = admin.env.app
    other = sign_in_admin(auth, "erin")
    original = label_store.widened_by_rename
    seen = {}

    def remove_charlie():
        seen["removal"] = other.remove(3, "charlie-lab")

    def widened_then_remove(conn, old, new):
        found = original(conn, old, new)
        # the rename holds its scope lock: the removal of an instance that carries env:lab runs now
        seen["remover"] = threading.Thread(target=remove_charlie)
        seen["remover"].start()
        seen["waited"] = _someone_waits_on_a_lock(app)
        return found

    monkeypatch.setattr(label_store, "widened_by_rename", widened_then_remove)
    renamed = admin.browser.patch("/api/v1/labels/env:lab", json={"name": "env:qa"}, headers=admin.code())
    seen["remover"].join(30)
    assert seen["waited"] is True
    assert renamed.status_code == 200, renamed.get_json()
    assert seen["removal"].status_code == 200, seen["removal"].get_json()
    actions = [(e["action"], e["result"]) for e in journal.entries(app)[-2:]]
    assert sorted(actions) == [("instance_removed", "ok"), ("label_renamed", "ok")]
    assert _all(app, "SELECT id FROM instances WHERE id = 3") == []


@pytest.mark.skipif(not on_postgres(), reason="PostgreSQL only: SQLite serialises every writer")
def test_rename_and_relabelling_of_a_carrier_do_not_deadlock(admin, auth, monkeypatch):
    app = admin.env.app
    other = sign_in_admin(auth, "erin")
    original_widened, original_set = label_store.widened_by_rename, label_store.set_instance_labels
    deleted = threading.Event()
    seen = {}

    def set_with_a_pause(conn, instance_id, names):
        # the old rows go, then the rename gets its turn before the new rows name env:lab again
        conn.execute(text("DELETE FROM instance_labels WHERE instance_id = :i"), {"i": instance_id})
        deleted.set()
        _someone_waits_on_a_lock(app, timeout=2.0)
        original_set(conn, instance_id, names)

    def relabel_charlie():
        seen["edit"] = other.patch(3, {"labels": ["env:lab", "fips"]})

    def widened_then_relabel(conn, old, new):
        found = original_widened(conn, old, new)
        seen["editor"] = threading.Thread(target=relabel_charlie)
        seen["editor"].start()
        deadline = time.monotonic() + 10
        while not deleted.is_set() and time.monotonic() < deadline:
            if _someone_waits_on_a_lock(app, timeout=0.1):
                break
        return found

    monkeypatch.setattr(label_store, "set_instance_labels", set_with_a_pause)
    monkeypatch.setattr(label_store, "widened_by_rename", widened_then_relabel)
    renamed = admin.browser.patch("/api/v1/labels/env:lab", json={"name": "env:qa"}, headers=admin.code())
    seen["editor"].join(30)
    assert renamed.status_code == 200, renamed.get_json()
    assert seen["edit"].status_code == 200, seen["edit"].get_json()
    # the edit waited for the rename: what it asked for is what charlie-lab carries
    assert sorted(_all(app, "SELECT label FROM instance_labels WHERE instance_id = 3")) == [("env:lab",), ("fips",)]


@pytest.mark.skipif(not on_postgres(), reason="PostgreSQL only: SQLite serialises every writer")
def test_deletion_and_relabelling_of_a_carrier_do_not_deadlock(admin, auth, monkeypatch):
    app = admin.env.app
    other = sign_in_admin(auth, "erin")
    original_set = label_store.set_instance_labels
    fresh = admin.code()
    seen = {}

    def delete_env_lab():
        seen["deletion"] = admin.browser.delete("/api/v1/labels/env:lab", headers=fresh)

    def set_with_a_pause(conn, instance_id, names):
        # the old rows go, then the deletion gets its turn before the new rows name env:lab again
        conn.execute(text("DELETE FROM instance_labels WHERE instance_id = :i"), {"i": instance_id})
        seen["deleter"] = threading.Thread(target=delete_env_lab)
        seen["deleter"].start()
        seen["waited"] = _someone_waits_on_a_lock(app)
        original_set(conn, instance_id, names)

    monkeypatch.setattr(label_store, "set_instance_labels", set_with_a_pause)
    edited = other.patch(3, {"labels": ["env:lab", "fips"]})
    seen["deleter"].join(30)
    assert seen["waited"] is True
    assert edited.status_code == 200, edited.get_json()
    assert seen["deletion"].status_code == 200, seen["deletion"].get_json()
    # the deletion waited for the edit: charlie-lab keeps only what survives it
    assert _all(app, "SELECT label FROM instance_labels WHERE instance_id = 3") == [("fips",)]
