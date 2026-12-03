import pytest

from tests.support.operators import anonymous, as_operator
from ucm_console import policy
from ucm_console.policy import declaration_of


def _ok(**kwargs):
    return {"data": kwargs or "ok"}


def test_unclassified_route_is_refused(app):
    app.add_url_rule("/api/v1/probe/unclassified", "probe_unclassified", _ok)
    client = app.test_client()
    as_operator(client, "console_admin")
    resp = client.get("/api/v1/probe/unclassified")
    assert resp.status_code == 403
    assert resp.get_json()["error"]["code"] == "unclassified_route"
    anonymous(client)
    assert client.get("/api/v1/probe/unclassified").status_code == 403


def test_every_rule_of_url_map_is_classified(app):
    rules = list(app.url_map.iter_rules())
    assert rules
    unclassified = sorted(r.rule for r in rules if declaration_of(app.view_functions[r.endpoint]) is None)
    assert unclassified == []
    # public routes are few and named
    public = sorted({r.endpoint for r in rules if declaration_of(app.view_functions[r.endpoint]).role == "public"})
    assert public == [
        "auth.enroll_confirm", "auth.enroll_password", "auth.enroll_totp", "auth.login", "auth.logout",
        "auth.second_factor", "auth.session_state", "core.health", "core.spa",
    ]


def test_role_minimum(app):
    app.add_url_rule(
        "/api/v1/probe/operator", "probe_operator",
        policy.policy(action="probe.act", role="fleet_operator")(lambda: _ok()),
    )
    client = app.test_client()
    anonymous(client)
    assert client.get("/api/v1/probe/operator").status_code == 401
    for role, status in (("fleet_viewer", 403), ("fleet_operator", 200), ("console_admin", 200),
                         ("unknown_role", 403)):
        as_operator(client, role)
        assert client.get("/api/v1/probe/operator").status_code == status, role


def test_scoped_route_is_refused_until_a_resolver_exists(app):
    app.add_url_rule(
        "/api/v1/probe/instances/<int:instance_id>", "probe_instance",
        policy.policy(action="probe.read", role="fleet_viewer", scope="instance")(lambda instance_id: _ok()),
    )
    # the scopes package fills the resolver: taken away, scoped routes are refused
    policy.set_scope_resolver(app, None)
    client = as_operator(app.test_client(), "console_admin")
    resp = client.get("/api/v1/probe/instances/7")
    assert resp.status_code == 403
    assert resp.get_json()["error"]["code"] == "scope_unavailable"

    seen = []
    policy.set_scope_resolver(app, lambda operator, decl, args: seen.append(args) or args["instance_id"] == 7)
    assert client.get("/api/v1/probe/instances/7").status_code == 200
    resp = client.get("/api/v1/probe/instances/8")
    assert resp.status_code == 404
    assert resp.get_json()["error"]["code"] == "not_found"
    assert seen == [{"instance_id": 7}, {"instance_id": 8}]


def test_declaration_is_validated():
    with pytest.raises(ValueError):
        policy.policy(action="x", role="root")
    with pytest.raises(ValueError):
        policy.policy(action="x", role="fleet_viewer", scope="galaxy")
    with pytest.raises(ValueError):
        policy.policy(action="x", role="public", fresh_code=True)
