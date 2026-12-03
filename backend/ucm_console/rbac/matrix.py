"""The three roles and what each may do, as data; and the check that every route of url_map is classified."""
from ..policy import PUBLIC, ROLES, SCOPES, declaration_of
from .visibility import INSTANCE_ARG

# role: the roles it includes, and whether it sees the whole fleet whatever its scope
ROLE_INFO = {
    "fleet_viewer": {"includes": [], "whole_fleet": False},
    "fleet_operator": {"includes": ["fleet_viewer"], "whole_fleet": False},
    "console_admin": {"includes": ["fleet_operator", "fleet_viewer"], "whole_fleet": True},
}

# action, phase (1: this version, 2: later), then console_admin, fleet_operator, fleet_viewer:
# yes, in_scope or no
_ACTIONS = (
    ("fleet.read", 1, "yes", "in_scope", "in_scope"),
    ("instance.open", 1, "yes", "in_scope", "in_scope"),
    ("instances.manage", 1, "yes", "no", "no"),
    ("instances.trust", 1, "yes", "no", "no"),
    ("instances.poll", 1, "yes", "in_scope", "no"),
    ("instances.operate", 2, "yes", "in_scope", "no"),
    ("console.administer", 1, "yes", "no", "no"),
    ("objectives.update", 1, "yes", "no", "no"),
    ("fleet.export", 1, "yes", "in_scope", "in_scope"),
    ("alerts.acknowledge", 1, "yes", "in_scope", "no"),
    ("audit.read", 1, "yes", "no", "no"),
)


def roles():
    return {
        "roles": [{"role": r, **ROLE_INFO[r]} for r in ROLES],
        "actions": [
            {"action": a, "phase": p, "allowed": {"console_admin": adm, "fleet_operator": op, "fleet_viewer": vw}}
            for a, p, adm, op, vw in _ACTIONS
        ],
    }


def matrix_faults(app):
    """Each rule of url_map that is not classified, or whose instance scope and <instance_id> do not go together.

    Both ways: a non-public route that names an instance is resolved against the scope, or it is a fault."""
    faults = []
    for rule in app.url_map.iter_rules():
        declaration = declaration_of(app.view_functions.get(rule.endpoint))
        if declaration is None:
            faults.append(f"{rule.rule}: no declaration")
            continue
        if not declaration.action or (declaration.role != PUBLIC and declaration.role not in ROLES) \
                or declaration.scope not in SCOPES:
            faults.append(f"{rule.rule}: invalid declaration")
        elif declaration.scope == "instance" and INSTANCE_ARG not in rule.arguments:
            faults.append(f"{rule.rule}: instance scope without <{INSTANCE_ARG}>")
        elif declaration.scope != "instance" and declaration.role != PUBLIC and INSTANCE_ARG in rule.arguments:
            faults.append(f"{rule.rule}: <{INSTANCE_ARG}> without instance scope")
    return faults
