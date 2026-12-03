import dataclasses

import pytest

from tests.support.audit import rows as audit_rows
from tests.support.operators import as_operator
from ucm_console import policy, settings
from ucm_console.audit import chain

NETWORKS = "access.allowed_networks"


@pytest.fixture
def admin(app):
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "10.0.0.5"
    return as_operator(client, "console_admin")


@pytest.fixture
def fresh_code(app):
    policy.set_fresh_code_checker(app, lambda operator, decl: True)


@pytest.fixture
def probe_int(monkeypatch):
    monkeypatch.setitem(settings.REGISTRY, "probe.period", settings.Definition("probe.period", "int", 60, (10, 3600)))


def _stored(app, key):
    with app.app_context():
        return settings.get(key)


def test_unknown_key_and_out_of_bounds_are_refused(app, admin, fresh_code, probe_int):
    resp = admin.put("/api/v1/settings", json={"no.such.key": 1})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "unknown_setting"

    for value in (9, 3601, "60", True, None):
        resp = admin.put("/api/v1/settings", json={"probe.period": value})
        assert resp.status_code == 400, value
        assert resp.get_json()["error"]["code"] == "invalid_setting"
    assert _stored(app, "probe.period") == 60

    for value in (["not-a-network"], "10.0.0.0/8", ["10.0.0.0/8"] * 300):
        resp = admin.put("/api/v1/settings", json={NETWORKS: value})
        assert resp.status_code == 400, value
    # a refused body changes nothing, even its valid part
    resp = admin.put("/api/v1/settings", json={"probe.period": 120, "no.such.key": 1})
    assert resp.status_code == 400
    assert _stored(app, "probe.period") == 60

    resp = admin.put("/api/v1/settings", json={"probe.period": 120})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["probe.period"] == 120
    assert _stored(app, "probe.period") == 120


def test_access_list_cannot_lock_the_caller_out(app, admin, fresh_code):
    resp = admin.put("/api/v1/settings", json={NETWORKS: ["192.168.0.0/24"]})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "would_lock_out"
    assert _stored(app, NETWORKS) == []

    resp = admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8", "192.168.0.0/24"]})
    assert resp.status_code == 200
    assert _stored(app, NETWORKS) == ["10.0.0.0/8", "192.168.0.0/24"]

    entries = [chain.from_row(r) for r in audit_rows(app)]
    done = [e for e in entries if e["action"] == "settings_changed" and e["result"] == "ok"]
    assert done[-1]["details"] == {"before": {NETWORKS: []}, "after": {NETWORKS: ["10.0.0.0/8", "192.168.0.0/24"]}}
    assert any(e["result"] == "refused" for e in entries if e["action"] == "settings_changed")


def test_fresh_code_route_is_refused_until_a_checker_exists(app, admin):
    # the authentication package installs one: take it away to see the policy alone
    policy.set_fresh_code_checker(app, None)
    assert admin.get("/api/v1/settings").status_code == 200
    resp = admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]})
    assert resp.status_code == 403
    assert resp.get_json()["error"]["code"] == "fresh_code_unavailable"
    assert _stored(app, NETWORKS) == []

    policy.set_fresh_code_checker(app, lambda operator, decl: False)
    resp = admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]})
    assert resp.status_code == 403
    assert resp.get_json()["error"]["code"] == "fresh_code_required"
    assert _stored(app, NETWORKS) == []

    policy.set_fresh_code_checker(app, lambda operator, decl: True)
    assert admin.put("/api/v1/settings", json={NETWORKS: ["10.0.0.0/8"]}).status_code == 200


def test_settings_need_console_admin(app):
    client = app.test_client()
    for role in ("fleet_viewer", "fleet_operator"):
        as_operator(client, role)
        assert client.get("/api/v1/settings").status_code == 403


def test_a_key_longer_than_its_column_is_refused(monkeypatch):
    monkeypatch.setattr(settings, "REGISTRY", dict(settings.REGISTRY))
    settings.define("k" * 100, "int", 1)
    with pytest.raises(ValueError):
        settings.define("k" * 101, "int", 1)


def test_rescue_command_without_a_stored_list_writes_no_entry(app, config, monkeypatch, capsys):
    from tests.support.audit import entries
    from ucm_console import cli

    monkeypatch.setenv("CONSOLE_DATA_DIR", str(config.data_dir))
    monkeypatch.setenv("CONSOLE_DATABASE_URL", config.database_url)
    monkeypatch.setenv("CONSOLE_KEY_ENCRYPTION_KEY", config.key.decode())
    monkeypatch.setenv("CONSOLE_ALLOWED_NETWORKS", "10.0.0.0/8")
    assert cli.main(["reset-access-list"]) == 0
    assert "10.0.0.0/8" in capsys.readouterr().out
    assert [e for e in entries(app) if e["action"] == "settings_changed"] == []


def test_rescue_command_resets_a_list_that_locks_everyone_out(app, config, monkeypatch, capsys):
    from tests.support.audit import entries
    from ucm_console import cli

    with app.app_context():
        settings.set(NETWORKS, ["203.0.113.0/24"])
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "10.0.0.5"
    assert client.get("/api/v1/settings").status_code == 403

    monkeypatch.setenv("CONSOLE_DATA_DIR", str(config.data_dir))
    monkeypatch.setenv("CONSOLE_DATABASE_URL", config.database_url)
    monkeypatch.setenv("CONSOLE_KEY_ENCRYPTION_KEY", config.key.decode())
    monkeypatch.setenv("CONSOLE_ALLOWED_NETWORKS", "10.0.0.0/8")
    assert cli.main(["reset-access-list"]) == 0
    assert "10.0.0.0/8" in capsys.readouterr().out
    # the stored list is gone: the console follows CONSOLE_ALLOWED_NETWORKS again
    assert _stored(app, NETWORKS) == []
    assert client.get("/api/v1/settings").status_code == 401
    reset = [e for e in entries(app) if e["action"] == "settings_changed"]
    assert reset[-1]["actor"] == "cli" and reset[-1]["result"] == "ok"
    assert reset[-1]["details"]["before"] == {NETWORKS: ["203.0.113.0/24"]}


def test_about_tells_where_the_key_comes_from(app, admin, config):
    resp = admin.get("/api/v1/settings/about")
    assert resp.status_code == 200
    assert resp.get_json()["data"] == {"key_source": "env"}
    app.extensions["ucm_console.config"] = dataclasses.replace(config, key_source="file")
    assert admin.get("/api/v1/settings/about").get_json()["data"] == {"key_source": "file"}
    for role in ("fleet_viewer", "fleet_operator"):
        as_operator(admin, role)
        assert admin.get("/api/v1/settings/about").status_code == 403


def test_console_address_is_one_ip_address_or_empty(app, admin, fresh_code):
    assert _stored(app, settings.CONSOLE_ADDRESS) == ""
    assert admin.get("/api/v1/settings").get_json()["data"][settings.CONSOLE_ADDRESS] == ""
    for value in ("console.example.com", "10.0.0.0/8", "198.51.100.20 ", 5, None, ["198.51.100.20"]):
        resp = admin.put("/api/v1/settings", json={settings.CONSOLE_ADDRESS: value})
        assert resp.status_code == 400, value
        assert resp.get_json()["error"]["code"] == "invalid_setting"
    for value, stored in (("198.51.100.20", "198.51.100.20"), ("2001:DB8::1", "2001:db8::1"), ("", "")):
        resp = admin.put("/api/v1/settings", json={settings.CONSOLE_ADDRESS: value})
        assert resp.status_code == 200, value
        assert _stored(app, settings.CONSOLE_ADDRESS) == stored
