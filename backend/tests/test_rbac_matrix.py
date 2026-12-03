"""Every route of url_map is classified, and the role it declares is the one the console enforces."""
import pytest

from tests.support.operators import as_operator
from ucm_console import policy
from ucm_console.policy import PUBLIC, ROLES, declaration_of
from ucm_console.rbac import matrix_faults


def _ok(**kwargs):
    return {"data": "ok"}


def test_every_route_declares_action_role_and_scope(app):
    assert len(list(app.url_map.iter_rules())) > 10
    assert matrix_faults(app) == []

    # a scoped route that names no instance, and a route without a declaration, are both faults
    app.add_url_rule("/api/v1/probe/everything", "probe_unnamed",
                     policy.policy(action="probe.read", role="fleet_viewer", scope="instance")(lambda: _ok()))
    app.add_url_rule("/api/v1/probe/bare", "probe_bare", lambda: _ok())
    # a route that names an instance but is not checked against the scope, as fleet or as none
    for scope in ("fleet", "none"):
        app.add_url_rule(f"/api/v1/probe/{scope}/<int:instance_id>", f"probe_named_{scope}",
                         policy.policy(action="probe.read", role="fleet_viewer", scope=scope)(lambda **kw: _ok()))
    # a public route has no operator and therefore no scope to check
    app.add_url_rule("/api/v1/probe/public/<int:instance_id>", "probe_public",
                     policy.policy(action="probe.read", role=PUBLIC, scope="none")(lambda **kw: _ok()))
    assert sorted(matrix_faults(app)) == [
        "/api/v1/probe/bare: no declaration",
        "/api/v1/probe/everything: instance scope without <instance_id>",
        "/api/v1/probe/fleet/<int:instance_id>: <instance_id> without instance scope",
        "/api/v1/probe/none/<int:instance_id>: <instance_id> without instance scope",
    ]


def _cases(app):
    adapter = app.url_map.bind("console.test")
    for rule in sorted(app.url_map.iter_rules(), key=lambda r: (r.rule, sorted(r.methods))):
        declaration = declaration_of(app.view_functions[rule.endpoint])
        if declaration.role == PUBLIC:
            continue
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            # ids that name nothing: no case changes the operators or sessions the next cases use
            path = adapter.build(rule.endpoint, {name: 999 for name in rule.arguments}, method=method)
            yield method, path, declaration


def test_role_by_route(app, auth):
    policy.set_fresh_code_checker(app, lambda operator, decl: True)
    # one signed-in operator per role: every case runs through a real session
    browsers = {}
    for role in ROLES:
        name = role.replace("_", "-")
        _, secret = auth.operator(name, role=role)
        browsers[role] = auth.browser()
        auth.sign_in(browsers[role], name, secret)
    played = 0
    for method, path, declaration in _cases(app):
        for role in ROLES:
            resp = browsers[role].open(path, method=method, json={})
            code = (resp.get_json(silent=True) or {}).get("error", {}).get("code")
            if ROLES.index(role) < ROLES.index(declaration.role):
                assert (resp.status_code, code) == (403, "forbidden"), (method, path, role)
            else:
                # allowed by role: the route itself answers (its own refusals are not about the role)
                assert resp.status_code not in (401, 500) and code != "forbidden", (method, path, role, resp.data)
            played += 1
    assert played >= 3 * 20


@pytest.mark.parametrize("role", ROLES)
def test_roles_route_lists_the_matrix(app, role):
    client = as_operator(app.test_client(), role)
    data = client.get("/api/v1/roles").get_json()["data"]
    assert [r["role"] for r in data["roles"]] == list(ROLES)
    assert data["roles"][2]["whole_fleet"] is True and data["roles"][0]["whole_fleet"] is False
    rows = {r["action"]: r for r in data["actions"]}
    assert rows["audit.read"]["allowed"] == {"console_admin": "yes", "fleet_operator": "no", "fleet_viewer": "no"}
    assert rows["fleet.read"]["allowed"] == {"console_admin": "yes", "fleet_operator": "in_scope",
                                             "fleet_viewer": "in_scope"}
    assert all(set(r["allowed"]) == set(ROLES) for r in data["actions"])
