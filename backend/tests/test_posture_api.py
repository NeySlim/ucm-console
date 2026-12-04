"""Routes of the posture: the overview's shape, a scope parameter that only narrows, and the leak probe."""
import pytest

from tests.support.inventory import sign_in_admin
from tests.support.posture import NOW, data, fleet_states, scoped_viewer
from tests.support.scope_probe import assert_no_leak
from ucm_console.collector.scheduler import PERIOD
from ucm_console.policy import declaration_of

READ_ROUTES = ("/api/v1/posture/overview", "/api/v1/posture/instances/1", "/api/v1/posture/instances/2",
               "/api/v1/posture/expiry?horizon=365", "/api/v1/posture/backups", "/api/v1/posture/versions",
               "/api/v1/objectives")


@pytest.fixture
def states(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    # something to show for each instance: causes, expiries, versions
    fleet_states(fleet, {
        1: {"answer": data(**{"backup.last_outcome": "failed"}), "key_days": 10},
        2: {"answer": data(version="3.4", **{"cas.expiring_90_days": 2, "cas.expiring_365_days": 3}),
            "certificate_days": 20},
        3: {"answer": data(version="3.3", **{"update.latest_version": "3.6"}), "key_days": 5},
        4: {"state": "down", "answered": False},
        5: {"answer": data(version="3.6", mode={"ha": True, "node_id": "a", "nodes": None})},
    })
    return fleet


def test_overview_shape(auth, states):
    admin = sign_in_admin(auth)
    body = admin.browser.get("/api/v1/posture/overview").get_json()["data"]
    assert set(body) == {"dimensions", "tiles", "queue", "matrix", "horizon", "versions"}
    assert body["dimensions"] == ["availability", "expiry", "backup", "version", "compliance", "link"]
    assert body["tiles"]["instances"] == 5
    assert body["tiles"]["by_worst"] == {"ok": 0, "watch": 0, "action": 4, "unread": 1}
    assert body["tiles"]["by_dimension"]["availability"] == {"ok": 3, "watch": 0, "action": 1, "unread": 1}
    row = {r["instance_id"]: r for r in body["matrix"]}
    assert set(row[1]["dimensions"]) == set(body["dimensions"])
    assert row[1]["dimensions"]["backup"] == {"verdict": "action", "code": "backup_failed",
                                              "params": {"last_outcome_at": data()["backup"]["last_outcome_at"]}}
    assert row[4]["worst"] == "action" and row[4]["dimensions"]["backup"]["verdict"] == "unread"
    assert row[5]["worst"] == "unread"
    assert [(q["instance_id"], q["nature"]) for q in body["queue"] if q["verdict"] == "action"][:1]
    assert {q["verdict"] for q in body["queue"]} == {"action", "watch"}
    assert body["horizon"] == [{"days": 30, "entries": 3}, {"days": 90, "entries": 3},
                               {"days": 365, "entries": 10}]
    assert body["versions"]["current"] == {"stable": {"version": "3.6", "source": "announced", "instance_id": 3,
                                                      "name": "charlie-lab"}}
    # the down instance answered nothing yet: no version
    assert body["versions"]["distribution"] == [
        {"version": v, "instances": 1} for v in ("3.3", "3.4", "3.5", "3.6", None)]


def test_overview_counts_active_authorities_read(auth, states):
    """The Authorities tile counts active CAs of fresh answers; a down instance's kept answer is not counted."""
    admin = sign_in_admin(auth)
    tiles = admin.browser.get("/api/v1/posture/overview").get_json()["data"]["tiles"]
    # four fresh answers of two active CAs each; the down instance (4) is apart, never zero
    assert tiles["authorities"] == {"active": 8, "read": 4}
    scoped = admin.browser.get("/api/v1/posture/overview?scope=env:production").get_json()["data"]["tiles"]
    assert scoped["authorities"]["read"] <= scoped["instances"]


def test_scope_parameter_cannot_widen(auth, states):
    viewer = scoped_viewer(auth, "vic", ["env:production"])
    ids = lambda path: sorted(r["instance_id"] for r in viewer.get(path).get_json()["data"]["matrix"])  # noqa
    assert ids("/api/v1/posture/overview") == [1, 2]
    assert ids("/api/v1/posture/overview?scope=client:acme") == [2]
    # a label of the fleet outside the scope, or one nobody carries: nothing
    for label in ("env:lab", "env:staging", "nobody:here"):
        body = viewer.get(f"/api/v1/posture/overview?scope={label}").get_json()["data"]
        assert body["matrix"] == [] and body["tiles"]["instances"] == 0 and body["queue"] == [], label
    assert viewer.get("/api/v1/posture/backups?scope=env:lab").get_json()["data"]["backups"] == []
    assert viewer.get("/api/v1/posture/instances/3").status_code == 404
    assert viewer.get("/api/v1/posture/instances/999").status_code == 404


@pytest.mark.parametrize("label", ["env:production", "client:acme"])
@pytest.mark.parametrize("role", ["fleet_viewer", "fleet_operator"])
def test_no_leak_on_each_route(states, label, role):
    client = states.test_client()
    reached = {r.rule for r in states.url_map.iter_rules() if r.endpoint.startswith("posture.")
               and declaration_of(states.view_functions[r.endpoint]).role in ("fleet_viewer", "fleet_operator")}
    assert reached == {"/api/v1/posture/overview", "/api/v1/posture/instances/<int:instance_id>",
                       "/api/v1/posture/expiry", "/api/v1/posture/backups", "/api/v1/posture/versions",
                       "/api/v1/objectives"}
    for path in READ_ROUTES:
        if path.endswith("/1") and label == "client:acme":
            continue
        assert_no_leak(client, path, label=label, role=role)


def test_versions_never_count_a_version_not_read_now(auth, states):
    """An instance not read at its last poll counts under no version: neither its enrolment's nor a kept one."""
    from sqlalchemy import text

    from tests.support.posture import put_state
    from ucm_console import db
    with db.engine_of(states).begin() as conn:
        conn.execute(text("UPDATE instances SET version = '3.0' WHERE id = 4"))
    put_state(states, 5, state="down", answer=data(version="3.6"), answered=False)
    body = sign_in_admin(auth).browser.get("/api/v1/posture/versions").get_json()["data"]
    rows = {r["instance_id"]: r for r in body["versions"]}
    assert rows[4]["version"] is None and rows[5]["version"] is None
    assert rows[4]["verdict"] == "unread"
    assert body["distribution"] == [{"version": v, "instances": n} for v, n in (("3.3", 1), ("3.4", 1), ("3.5", 1),
                                                                                (None, 2))]
    assert (body["on_current"], body["read"], body["unread"]) == (0, 3, 2)


def test_release_tile_and_versions_card_count_the_same_fresh_versions(auth, states):
    """One figure on the current release and one denominator, served alike by the overview and Versions."""
    from sqlalchemy import text

    from tests.support.posture import put_state
    from ucm_console import db
    put_state(states, 1, answer=data(version="3.2", update_channel=None))
    put_state(states, 2, answer=data(version="3.6"))
    put_state(states, 5, state="unsupported", answer=data(version="3.6"))
    with db.engine_of(states).begin() as conn:
        conn.execute(text("UPDATE instances SET version = '3.0' WHERE id = 4"))
    browser = sign_in_admin(auth).browser
    overview = browser.get("/api/v1/posture/overview").get_json()["data"]["versions"]
    page = browser.get("/api/v1/posture/versions").get_json()["data"]
    codes = {r["instance_id"]: r["code"] for r in page["versions"]}
    assert codes[1] == "version_no_reference" and codes[5] == "version_unsupported"
    for body in (overview, page):
        dist = body["distribution"]
        currents = {c["version"] for c in body["current"].values()}
        assert dist == [{"version": v, "instances": n} for v, n in (("3.2", 1), ("3.3", 1), ("3.6", 1), (None, 2))]
        assert body["on_current"] == sum(d["instances"] for d in dist if d["version"] in currents) == 1
        assert body["read"] == sum(d["instances"] for d in dist if d["version"] is not None) == 3
        assert body["unread"] == sum(d["instances"] for d in dist if d["version"] is None) == 2


def test_backups_and_versions_give_the_address(auth, states):
    """Each row names its instance and its address, as Instances does."""
    from sqlalchemy import text

    from ucm_console import db
    with db.engine_of(states).connect() as conn:
        urls = dict(conn.execute(text("SELECT id, url FROM instances")).all())
    browser = sign_in_admin(auth).browser
    for path in ("/api/v1/posture/backups", "/api/v1/posture/versions"):
        rows = browser.get(path).get_json()["data"]["backups" if "backups" in path else "versions"]
        assert {r["instance_id"]: r["url"] for r in rows} == urls, path


def test_backups_count_each_code(auth, states):
    # 1 failed, 2 and 3 in order, 4 never answered, 5 without a schedule
    from tests.support.posture import put_state
    put_state(states, 5, answer=data(**{"backup.scheduled": False, "backup.last_archive_at": None}))
    body = sign_in_admin(auth).browser.get("/api/v1/posture/backups").get_json()["data"]
    assert body["by_verdict"] == {"ok": 2, "watch": 0, "action": 2, "unread": 1}
    assert body["by_code"] == {"backup_ok": 2, "backup_failed": 1, "backup_not_scheduled": 1, "not_read": 1}
    viewer = scoped_viewer(auth, "vic", ["client:acme"])
    narrowed = viewer.get("/api/v1/posture/backups").get_json()["data"]
    assert narrowed["by_code"] == {"backup_ok": 1, "not_read": 1}


def test_versions_name_package_and_database(auth, states):
    from tests.support.posture import put_state
    put_state(states, 2, answer=data(install={"family": "rpm-el9"},
                                     database={"engine": "postgresql", "server_version": "16.4"}))
    rows = {r["instance_id"]: r for r in
            sign_in_admin(auth).browser.get("/api/v1/posture/versions").get_json()["data"]["versions"]}
    assert (rows[2]["package"], rows[2]["database"]) == ("rpm-el9", {"engine": "postgresql", "server_version": "16.4"})
    assert (rows[1]["package"], rows[1]["database"]) == ("deb", {"engine": "sqlite", "server_version": "3.46.1"})
    # never answered: nothing known of it
    assert (rows[4]["package"], rows[4]["database"]) == (None, None)


def test_versions_row_is_the_fresh_reading_only(auth, states):
    """Channel, package and database come from the last poll, as the version: none from a kept answer."""
    from tests.support.posture import put_state
    put_state(states, 5, state="down", answered=False,
              answer=data(install={"family": "rpm-el9"}, database={"engine": "postgresql", "server_version": "16.4"}))
    rows = {r["instance_id"]: r for r in
            sign_in_admin(auth).browser.get("/api/v1/posture/versions").get_json()["data"]["versions"]}
    assert (rows[5]["version"], rows[5]["channel"], rows[5]["package"], rows[5]["database"]) == (None, None, None, None)
    assert (rows[1]["channel"], rows[1]["package"]) == ("stable", "deb")
