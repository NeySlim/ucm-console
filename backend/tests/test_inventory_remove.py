"""Removing an instance: the instance revokes its key, then the console erases it and everything that names it."""
import threading

from sqlalchemy import inspect, text

from tests.support import audit as journal
from ucm_console import db

pytest_plugins = ("tests.support.loopback", "tests.support.inventory")


def _count(app, sql, params=None):
    with db.engine_of(app).connect() as conn:
        return conn.execute(text(sql), params or {}).scalar_one()


def test_remove_revokes_then_erases(admin, fake_instance):
    fake_instance.key_id = 31
    data = admin.added(fake_instance, labels=["env:lab"])
    resp = admin.remove(data["id"], "pki")
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["data"] == {"id": data["id"], "removed": True, "revocation": "revoked"}
    assert fake_instance.revoked == [31]
    assert fake_instance.requests()[-1][:2] == ("DELETE", "/api/v2/account/apikeys/31")
    app = admin.env.app
    assert _count(app, "SELECT COUNT(*) FROM instances") == 0
    assert _count(app, "SELECT COUNT(*) FROM instance_labels") == 0
    entry = journal.entries(app)[-1]
    assert (entry["action"], entry["result"]) == ("instance_removed", "ok")
    assert entry["details"]["revocation"] == "revoked" and entry["details"]["key_prefix"] == fake_instance.key_prefix
    assert admin.browser.get(f"/api/v1/instances/{data['id']}").status_code == 404


def test_remove_while_unreachable_erases_and_says_so(admin, fake_instance):
    data = admin.added(fake_instance)
    fake_instance.respond(close=True)
    resp = admin.remove(data["id"], "pki")
    assert resp.status_code == 200
    assert resp.get_json()["data"] == {"id": data["id"], "removed": True, "revocation": "unreachable",
                                       "key_prefix": fake_instance.key_prefix}
    assert fake_instance.revoked == []
    assert _count(admin.env.app, "SELECT COUNT(*) FROM instances") == 0
    details = journal.entries(admin.env.app)[-1]["details"]
    assert details["revocation"] == "unreachable" and details["diagnostic"] == "down"


def _children(conn):
    """Every table with a foreign key to instances, and its column."""
    insp = inspect(conn)
    found = {}
    for table in insp.get_table_names():
        if conn.dialect.name == "sqlite":
            # the SQLite inspector does not report the delete rule: the base itself does
            for fk in conn.execute(text(f'PRAGMA foreign_key_list("{table}")')).mappings():
                if fk["table"] == "instances":
                    found[table] = (fk["from"], fk["on_delete"])
            continue
        for fk in insp.get_foreign_keys(table):
            if fk["referred_table"] == "instances":
                found[table] = (fk["constrained_columns"][0], (fk.get("options") or {}).get("ondelete"))
    return found


def _fill(conn, table, column, ident):
    """One row naming the instance; the other required columns get a plain value of their type."""
    values = {column: ident}
    insp = inspect(conn)
    refs = {fk["constrained_columns"][0]: fk for fk in insp.get_foreign_keys(table)}
    for col in insp.get_columns(table):
        name = col["name"]
        if name in values or col["nullable"] or col.get("default") is not None or col.get("autoincrement") is True:
            continue
        if name in refs and refs[name]["referred_table"] == "labels":
            conn.execute(text("INSERT INTO labels (name) VALUES ('cascade-probe') ON CONFLICT DO NOTHING"))
            values[name] = "cascade-probe"
        elif name in refs:
            raise AssertionError(f"{table}.{name}: teach this test how to fill a reference to {refs[name]['referred_table']}")
        else:
            values[name] = 1 if "INT" in str(col["type"]).upper() else "x"
    conn.execute(text(f'INSERT INTO "{table}" ({", ".join(values)}) VALUES ({", ".join(":" + c for c in values)})'),
                 values)


def test_remove_cascades_on_both_engines(admin, fake_instance):
    data = admin.added(fake_instance)
    app = admin.env.app
    with db.engine_of(app).begin() as conn:
        children = _children(conn)
        assert "instance_labels" in children
        for table, (column, _) in children.items():
            _fill(conn, table, column, data["id"])
    # every table that names an instance goes with it, by the base itself
    assert {t: rule for t, (_, rule) in children.items()} == {t: "CASCADE" for t in children}
    for table, (column, _) in children.items():
        assert _count(app, f'SELECT COUNT(*) FROM "{table}" WHERE "{column}" = :i', {"i": data["id"]}) == 1
    assert admin.remove(data["id"], "pki").status_code == 200
    for table, (column, _) in children.items():
        assert _count(app, f'SELECT COUNT(*) FROM "{table}" WHERE "{column}" = :i', {"i": data["id"]}) == 0, table


def test_remove_needs_typed_name_and_fresh_code(admin, fake_instance):
    data = admin.added(fake_instance, name="Branch office")
    resp = admin.remove(data["id"], "Branch office", code=False)
    assert resp.status_code == 403 and resp.get_json()["error"]["code"] == "fresh_code_required"
    code = admin.code()
    for typed in ("branch office", "Branch", None):
        resp = admin.browser.delete(f"/api/v1/instances/{data['id']}", json={"name": typed}, headers=code)
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "name_mismatch"
    assert fake_instance.revoked == []
    # refused for the name: the same code still opens the removal
    resp = admin.browser.delete(f"/api/v1/instances/{data['id']}", json={"name": "Branch office"}, headers=code)
    assert resp.status_code == 200
    assert _count(admin.env.app, "SELECT COUNT(*) FROM instances") == 0


def test_removed_instance_leaves_no_scope_behind(admin, fake_instance, auth):
    data = admin.added(fake_instance)
    oid, _ = auth.operator("vic", role="fleet_viewer")
    resp = admin.browser.put(f"/api/v1/operators/{oid}/scope", json={"kind": "instances", "values": [data["id"]]},
                             headers=admin.code())
    assert resp.status_code == 200
    assert admin.remove(data["id"], "pki").status_code == 200
    app = admin.env.app
    assert _count(app, "SELECT COUNT(*) FROM operator_scopes WHERE operator_id = :o", {"o": oid}) == 0
    # no scope left: the operator sees nothing, never the whole fleet
    assert admin.browser.get(f"/api/v1/operators/{oid}/scope").get_json()["data"]["kind"] is None


def test_ids_are_never_reused(admin, fake_instance):
    first = admin.added(fake_instance)
    assert admin.remove(first["id"], "pki").status_code == 200
    fake_instance.respond()
    second = admin.added(fake_instance)
    assert second["id"] > first["id"]


def test_remove_refuses_when_the_key_changed_meanwhile(admin, fake_instance, auth, monkeypatch):
    from tests.support.inventory import sign_in_admin
    from ucm_console.inventory import routes

    data = admin.added(fake_instance)
    other = sign_in_admin(auth, "erin")
    revoke = routes._revoke

    def key_replaced_first(r):
        # another admin pastes the key again between the removal's read and its DELETE; a thread of its
        # own, so its request does not share the removal's application context
        answers = []
        put = threading.Thread(target=lambda: answers.append(other.browser.put(
            f"/api/v1/instances/{data['id']}/key", json={"api_key": fake_instance.api_key}, headers=other.code())))
        put.start()
        put.join(30)
        assert answers and answers[0].status_code == 200, answers and answers[0].get_json()
        return revoke(r)

    monkeypatch.setattr(routes, "_revoke", key_replaced_first)
    resp = admin.remove(data["id"], "pki")
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "changed"
    app = admin.env.app
    assert _count(app, "SELECT COUNT(*) FROM instances") == 1
    assert _count(app, "SELECT revision FROM instances WHERE id = :i", {"i": data["id"]}) == 1
    assert [e["action"] for e in journal.entries(app)][-2:] == ["key_replaced", "instance_removed"]


def test_a_refused_removal_records_the_revocation(admin, fake_instance, auth, monkeypatch):
    from tests.support.inventory import sign_in_admin
    from ucm_console.inventory import routes

    fake_instance.key_id = 31
    data = admin.added(fake_instance)
    other = sign_in_admin(auth, "erin")
    revoke = routes._revoke

    def trusted_after_revocation(r):
        outcome = revoke(r)
        answers = []
        post = threading.Thread(target=lambda: answers.append(other.browser.post(
            f"/api/v1/instances/{data['id']}/trust", json={"fingerprint": fake_instance.certificate.sha256},
            headers=other.code())))
        post.start()
        post.join(30)
        assert answers and answers[0].status_code == 200, answers and answers[0].get_json()
        return outcome

    monkeypatch.setattr(routes, "_revoke", trusted_after_revocation)
    resp = admin.remove(data["id"], "pki")
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "changed"
    assert fake_instance.revoked == [31]
    entry = journal.entries(admin.env.app)[-1]
    assert (entry["action"], entry["result"]) == ("instance_removed", "refused")
    assert entry["details"] == {"url": data["url"], "key_prefix": fake_instance.key_prefix, "reason": "changed",
                                "revocation": "revoked"}
