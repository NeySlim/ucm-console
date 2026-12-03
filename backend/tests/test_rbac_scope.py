"""Scopes: an operator sees, counts and reaches only the instances of their scope; only an admin changes it."""
from sqlalchemy import text

from tests.support import audit as journal
from tests.support.fleet import add_label
from ucm_console import db, rbac


def _admin(auth):
    oid, secret = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", secret)
    return b, secret


def _put(auth, admin, secret, oid, body, code=True):
    headers = {"X-Fresh-Code": auth.fresh(secret)} if code else {}
    return admin[0].put(f"/api/v1/operators/{oid}/scope", json=body, headers=headers)


def _viewer(auth, admin, scope, username="vic", role="fleet_viewer"):
    oid, secret = auth.operator(username, role=role)
    if scope is not None:
        assert _put(auth, admin, admin[1], oid, scope).status_code == 200
    b = auth.browser("10.0.0.9")
    auth.sign_in(b, username, secret)
    return b, oid, secret


def _ids(browser):
    resp = browser.get("/api/v1/test-fleet")
    assert resp.status_code == 200, resp.data
    return [i["id"] for i in resp.get_json()["data"]]


def test_viewer_scoped_to_a_label_lists_only_its_instances(auth, fleet):
    admin = _admin(auth)
    viewer, _, _ = _viewer(auth, admin, {"kind": "labels", "values": ["env:production"]})
    assert _ids(viewer) == [1, 2]
    assert viewer.get("/api/v1/test-fleet/2").get_json()["data"] == {"id": 2, "name": "bravo-prod"}

    # at least one of the labels
    wide, _, _ = _viewer(auth, admin, {"kind": "labels", "values": ["env:lab", "client:acme"]}, "wes")
    assert _ids(wide) == [2, 3, 4]
    listed, _, _ = _viewer(auth, admin, {"kind": "instances", "values": [3, 5]}, "lin", "fleet_operator")
    assert _ids(listed) == [3, 5]
    everyone, _, _ = _viewer(auth, admin, {"kind": "all"}, "ali")
    assert _ids(everyone) == [1, 2, 3, 4, 5]
    # no scope recorded: nothing; an admin: everything
    bare, _, _ = _viewer(auth, admin, None, "nob")
    assert _ids(bare) == []
    assert bare.get("/api/v1/test-fleet/1").status_code == 404
    assert _ids(admin[0]) == [1, 2, 3, 4, 5]


def test_guessed_identifier_outside_scope_answers_as_unknown(auth, fleet):
    admin = _admin(auth)
    viewer, _, _ = _viewer(auth, admin, {"kind": "labels", "values": ["env:production"]})
    hidden = viewer.get("/api/v1/test-fleet/3")
    unknown = viewer.get("/api/v1/test-fleet/999")
    assert hidden.status_code == unknown.status_code == 404
    assert hidden.data == unknown.data
    assert hidden.get_json() == {"error": {"code": "not_found", "message": "Not found."}}
    assert hidden.headers.get("Content-Type") == unknown.headers.get("Content-Type")
    assert hidden.headers.get("Content-Length") == unknown.headers.get("Content-Length")
    # an admin asking for an instance that does not exist gets the same answer
    assert admin[0].get("/api/v1/test-fleet/999").data == unknown.data


def test_outside_scope_request_is_audited(auth, fleet):
    admin = _admin(auth)
    viewer, vic, _ = _viewer(auth, admin, {"kind": "labels", "values": ["env:production"]})
    before = len(journal.entries(auth.app))
    assert viewer.get("/api/v1/test-fleet/1").status_code == 200
    assert viewer.get("/api/v1/test-fleet/3").status_code == 404
    assert viewer.get("/api/v1/test-fleet/999").status_code == 404
    written = journal.entries(auth.app)[before:]
    assert [(e["action"], e["result"], e["actor"], e["instance_id"], e["instance_name"]) for e in written] == [
        ("out_of_scope", "refused", str(vic), "3", "charlie-lab"),
        ("out_of_scope", "refused", str(vic), "999", None),
    ]
    assert written[0]["details"] == {"action": "test.fleet.read", "known": True}
    assert written[1]["details"] == {"action": "test.fleet.read", "known": False}


def test_label_added_to_instance_widens_at_next_request(auth, fleet):
    admin = _admin(auth)
    viewer, _, _ = _viewer(auth, admin, {"kind": "labels", "values": ["env:production"]})
    assert viewer.get("/api/v1/test-fleet/3").status_code == 404
    with db.engine_of(auth.app).begin() as conn:
        add_label(conn, 3, "env:production")
    assert viewer.get("/api/v1/test-fleet/3").status_code == 200
    assert _ids(viewer) == [1, 2, 3]
    with db.engine_of(auth.app).begin() as conn:
        conn.execute(text("DELETE FROM instance_labels WHERE instance_id = 1"))
    assert _ids(viewer) == [2, 3]


def test_scope_change_renews_sessions(auth, fleet):
    admin = _admin(auth)
    viewer, vic, secret = _viewer(auth, admin, {"kind": "labels", "values": ["env:production"]})
    assert _ids(viewer) == [1, 2]
    with db.engine_of(auth.app).connect() as conn:
        before = set(conn.execute(text("SELECT id_hash FROM sessions WHERE operator_id = :o"),
                                  {"o": vic}).scalars())
    assert _put(auth, admin, admin[1], vic, {"kind": "instances", "values": [4]}).status_code == 200
    with db.engine_of(auth.app).connect() as conn:
        after = set(conn.execute(text("SELECT id_hash FROM sessions WHERE operator_id = :o"),
                                 {"o": vic}).scalars())
    assert len(after) == len(before) == 1 and not after & before
    # the old session id opens nothing; signed in again, the new scope applies
    assert viewer.get("/api/v1/test-fleet").status_code == 401
    auth.sign_in(viewer, "vic", secret)
    assert _ids(viewer) == [4]


def test_empty_scope_is_refused(auth, fleet):
    admin = _admin(auth)
    vic, _ = auth.operator("vic", role="fleet_viewer")
    assert _put(auth, admin, admin[1], vic, {"kind": "labels", "values": ["env:lab"]}).status_code == 200
    for body in ({"kind": "labels", "values": []}, {"kind": "instances", "values": []},
                 {"kind": "labels"}, {"kind": "labels", "values": ["  "]}):
        resp = _put(auth, admin, admin[1], vic, body)
        assert resp.status_code == 400, body
        assert resp.get_json()["error"]["code"] == "scope_empty", body
    for body in ({"kind": "galaxy", "values": ["x"]}, {"kind": "instances", "values": ["three"]},
                 {"kind": "instances", "values": [999]}, {"kind": "all", "values": ["env:lab"]}, []):
        resp = _put(auth, admin, admin[1], vic, body)
        assert resp.status_code == 400, body
        assert resp.get_json()["error"]["code"] == "invalid_scope", body
    scope = admin[0].get(f"/api/v1/operators/{vic}/scope").get_json()["data"]
    assert scope == {"operator_id": vic, "kind": "labels", "values": ["env:lab"], "whole_fleet": False}
    refused = [e for e in journal.entries(auth.app) if e["action"] == "scope_changed" and e["result"] == "refused"]
    assert len(refused) == 9
    assert refused[0]["details"] == {"operator_id": vic, "reason": "scope_empty"}


def test_scope_change_needs_admin_and_fresh_code(auth, fleet):
    admin = _admin(auth)
    vic, _ = auth.operator("vic", role="fleet_viewer")
    sam, sam_secret = auth.operator("sam", role="fleet_operator")
    operator = auth.browser("10.0.0.11")
    auth.sign_in(operator, "sam", sam_secret)
    body = {"kind": "all"}
    resp = operator.put(f"/api/v1/operators/{vic}/scope", json=body,
                        headers={"X-Fresh-Code": auth.fresh(sam_secret)})
    assert (resp.status_code, resp.get_json()["error"]["code"]) == (403, "forbidden")
    assert operator.get(f"/api/v1/operators/{sam}/scope").status_code == 403

    resp = _put(auth, admin, admin[1], vic, body, code=False)
    assert (resp.status_code, resp.get_json()["error"]["code"]) == (403, "fresh_code_required")
    resp = admin[0].put(f"/api/v1/operators/{vic}/scope", json=body, headers={"X-Fresh-Code": "000000"})
    assert resp.status_code == 403
    assert admin[0].get(f"/api/v1/operators/{vic}/scope").get_json()["data"]["kind"] is None

    resp = _put(auth, admin, admin[1], vic, body)
    assert resp.status_code == 200
    assert resp.get_json()["data"] == {"operator_id": vic, "kind": "all", "values": [], "whole_fleet": True}
    resp = _put(auth, admin, admin[1], vic, {"kind": "labels", "values": ["Env:Lab", "env:lab", "client:acme"]})
    assert resp.get_json()["data"]["values"] == ["client:acme", "env:lab"]
    changed = [e for e in journal.entries(auth.app) if e["action"] == "scope_changed" and e["result"] == "ok"]
    assert [e["details"] for e in changed] == [
        {"operator_id": vic, "before": None, "after": {"kind": "all", "values": []}},
        {"operator_id": vic, "before": {"kind": "all", "values": []},
         "after": {"kind": "labels", "values": ["client:acme", "env:lab"]}},
    ]
    assert _put(auth, admin, admin[1], 9999, body).status_code == 404


def test_scope_goes_with_its_operator(auth, fleet):
    admin = _admin(auth)
    vic, _ = auth.operator("vic", role="fleet_viewer")
    assert _put(auth, admin, admin[1], vic, {"kind": "labels", "values": ["env:lab"]}).status_code == 200
    with db.engine_of(auth.app).begin() as conn:
        conn.execute(text("DELETE FROM operators WHERE id = :i"), {"i": vic})
        left = conn.execute(text("SELECT COUNT(*) FROM operator_scopes")).scalar_one()
    assert left == 0


def test_label_chosen_in_the_interface_never_widens_the_scope(auth, fleet):
    admin = _admin(auth)
    _, vic, _ = _viewer(auth, admin, {"kind": "labels", "values": ["env:production"]})

    class Vic:
        id, role = vic, "fleet_viewer"

    class Admin:
        id, role = 0, "console_admin"

    with auth.app.app_context(), db.engine_of(auth.app).connect() as conn:
        view = lambda who, scope: rbac.instances_in_view(who, scope, conn)  # noqa: E731
        assert view(Vic, None) == view(Vic, "") == view(Vic, "  ") == [1, 2]
        assert view(Vic, " Client:ACME ") == [2]
        # a label carried only outside the scope answers like a label nobody carries
        assert view(Vic, "env:lab") == view(Vic, "no:such-label") == view(Vic, "not a label") == []
        assert view(Admin, "env:lab") == [3]
