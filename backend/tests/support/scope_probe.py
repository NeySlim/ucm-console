"""Leak probe: play a route as an operator limited to one label, and fail on anything of an instance outside it.

Every route that shows instances goes through it (`assert_no_leak(client, path)`), with a fleet in the base
where the chosen label holds some instances and not others.
"""
import json
import re

from sqlalchemy import text

from ucm_console import db, policy, rbac
from ucm_console.auth import clock

from .operators import ENVIRON_KEY, FakeOperator, _environ_loader

PROBE_USERNAME = "scope-probe"
# a number under one of these keys is a count: it must never count the whole fleet
COUNT_KEYS = re.compile(r"^(total|count|answering|.*_(total|count))$")
ID_KEYS = re.compile(r"^(id|.*_id|.*_ids)$")


def _probe_operator(app, role, label):
    """An operator in the base whose scope is this one label; reused between calls."""
    with db.engine_of(app).begin() as conn:
        oid = conn.execute(text("SELECT id FROM operators WHERE username = :u"), {"u": PROBE_USERNAME}).scalar()
        if oid is None:
            now = clock.now()
            oid = conn.execute(text(
                "INSERT INTO operators (username, display_name, email, role, state, password_hash, "
                "must_change_password, created_at, updated_at) "
                "VALUES (:u, :u, '', :r, 'disabled', '!', 1, :t, :t) RETURNING id"),
                {"u": PROBE_USERNAME, "r": role, "t": now}).scalar_one()
        conn.execute(text("UPDATE operators SET role = :r WHERE id = :i"), {"r": role, "i": oid})
        rbac.write_scope(conn, oid, rbac.Scope("labels", (label,)))
    return oid


def _split_label(fleet):
    labels = sorted({label for instance in fleet.values() for label in instance.labels})
    for label in labels:
        holders = [i for i in fleet.values() if label in i.labels]
        if 0 < len(holders) < len(fleet):
            return label
    raise AssertionError("the probe needs a label that some instances carry and others do not")


def _walk(value, key=None, listed=False):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _walk(v, str(k))
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v, key, True)
    else:
        yield key, value, listed


def _faults(body, data, fleet, visible):
    hidden = [i for i in fleet.values() if i.id not in visible]
    faults = []
    for instance in hidden:
        for what, value in (("name", instance.name), ("address", instance.address)):
            if value and value in body:
                faults.append(f"{what} of instance {instance.id}")
    hidden_ids = {str(i.id) for i in hidden}
    if data is None:
        # not JSON: an identifier alone in a cell or a field
        for token in re.findall(r"(?<![\w.:-])\d+(?![\w.:-])", body):
            if token in hidden_ids:
                faults.append(f"identifier {token}")
        return faults
    for key, value, listed in _walk(data):
        if key is None or isinstance(value, bool):
            continue
        # an id field, or an element of a list of instances
        if (ID_KEYS.match(key) or (listed and "instance" in key)) and str(value) in hidden_ids:
            faults.append(f"identifier {value} under {key!r}")
        if COUNT_KEYS.match(key) and isinstance(value, int) and value == len(fleet) != len(visible):
            faults.append(f"count {value} under {key!r} counts the whole fleet")
        if "instance" in key and isinstance(value, int) and not listed and not ID_KEYS.match(key) \
                and value > len(visible):
            faults.append(f"count {value} under {key!r} is more than the {len(visible)} instances in scope")
    return faults


def assert_no_leak(client, path, method="GET", label=None, role="fleet_viewer", **request):
    """Play `path` as a `role` limited to `label` (by default one that splits the fleet) and check the answer."""
    app = client.application
    with app.app_context():
        with db.engine_of(app).connect() as conn:
            fleet = rbac.fleet(conn)
    label = label or _split_label(fleet)
    oid = _probe_operator(app, role, label)
    visible = {i.id for i in fleet.values() if label in i.labels}

    points = policy.points(app)
    loader, had, saved = points.operator_loader, ENVIRON_KEY in client.environ_base, client.environ_base.get(ENVIRON_KEY)
    policy.set_operator_loader(app, _environ_loader)
    client.environ_base[ENVIRON_KEY] = FakeOperator(id=oid, role=role)
    try:
        resp = client.open(path, method=method, **request)
    finally:
        points.operator_loader = loader
        if had:
            client.environ_base[ENVIRON_KEY] = saved
        else:
            client.environ_base.pop(ENVIRON_KEY, None)

    assert 200 <= resp.status_code < 300, f"{method} {path} answered {resp.status_code}: the probe cannot judge it"
    body = resp.get_data(as_text=True)
    try:
        data = json.loads(body) if resp.is_json else None
    except ValueError:
        data = None
    faults = _faults(body, data, fleet, visible)
    assert not faults, f"{method} {path} shows what is outside the scope of {label!r}: {', '.join(faults)}"
