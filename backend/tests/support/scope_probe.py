"""Leak probe: play a route as an operator limited to one label, and fail on anything of an instance outside it.

Every route that shows instances goes through it (`assert_no_leak(client, path)`), with a fleet in the base
where the chosen label holds some instances and not others. Body, decoded JSON and headers are read; the route
is played again with `?scope=` naming each label of the fleet; one carried only outside the scope must answer
with the status of a label nobody carries.
"""
import json
import re
from urllib.parse import parse_qsl, urlencode

from sqlalchemy import text

from ucm_console import db, policy, rbac
from ucm_console.auth import clock

from .operators import ENVIRON_KEY, FakeOperator, _environ_loader

PROBE_USERNAME = "scope-probe"
# an integer under one of these keys, under a by_* key, or under a key naming instances is a count of instances:
# it never exceeds the instances in scope
COUNT_KEYS = re.compile(r"^(total|count|answering|.*_(total|count))$")
ID_KEYS = re.compile(r"^(id|ids|.*_id|.*_ids)$")
INSTANCE_PATH = re.compile(r"/instances/(\d+)(?!\d)")
COUNT_HEADER = re.compile(r"count|total", re.I)
UNKNOWN_LABEL = "probe:no-such-label"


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


def _walk(value, path=(), listed=False):
    """(keys above, value, kind) for each leaf; kind is 'item' in a list, 'value' else, 'key' for a dict key."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield path, str(k), "key"
            yield from _walk(v, path + (str(k),))
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v, path, True)
    else:
        yield path, value, "item" if listed else "value"


def _text_faults(text, hidden, where):
    """Names and addresses of hidden instances, and paths that name one, in a piece of decoded text."""
    faults = []
    for instance in hidden.values():
        for what, value in (("name", instance.name), ("address", instance.address)):
            if value and value in text:
                faults.append(f"{what} of instance {instance.id} {where}")
    for ident in INSTANCE_PATH.findall(text):
        if int(ident) in hidden:
            faults.append(f"path of instance {ident} {where}")
    return faults


def _is_count(path, kind, not_counts=frozenset()):
    key = path[-1] if path else ""
    if ID_KEYS.match(key) or not_counts.intersection(path):
        return False
    if COUNT_KEYS.match(key) or any(k.startswith("by_") for k in path):
        return True
    # a list under a key naming instances holds their identifiers, not counts
    return "instance" in key and kind == "value"


def _faults(resp, fleet, visible, not_counts=frozenset(), not_ids=frozenset()):
    hidden = {i.id: i for i in fleet.values() if i.id not in visible}
    hidden_ids = {str(i) for i in hidden}
    body = resp.get_data(as_text=True)
    faults = _text_faults(body, hidden, "in the body")
    for name, value in resp.headers.items():
        faults += _text_faults(value, hidden, f"in header {name}")
        if COUNT_HEADER.search(name) and value.strip().isdigit() and int(value) > len(visible):
            faults.append(f"count {value} in header {name} is more than the {len(visible)} instances in scope")
    try:
        data = json.loads(body) if resp.is_json else None
    except ValueError:
        data = None
    if data is None:
        # not JSON: an identifier alone in a cell or a field
        for token in re.findall(r"(?<![\w.:-])\d+(?![\w.:-])", body):
            if token in hidden_ids:
                faults.append(f"identifier {token}")
        return faults
    for path, value, kind in _walk(data):
        key = path[-1] if path else ""
        if isinstance(value, str):
            # decoded: a name that JSON escapes is still found
            faults += _text_faults(value, hidden, f"under {key!r}")
        # a key made of a hidden id is a table indexed by instance, under whatever key, or at the top
        if kind == "key":
            # the keys right under a name of not_ids are buckets (days, sizes), not instances
            if value in hidden_ids and key not in not_ids:
                faults.append(f"identifier {value} as a key under {key or 'the top'!r}")
            continue
        if isinstance(value, bool):
            continue
        # a bare list as the whole answer (`ok([1, 3])`, `ok(["1"])`) is a list of instance ids, unless not_ids
        # names its place ("data", or "" for the top)
        if kind == "item" and path in ((), ("data",)) and isinstance(value, (int, str)) \
                and str(value) in hidden_ids and key not in not_ids:
            faults.append(f"identifier {value} in a bare list under {key or 'the top'!r}")
        if not path:
            continue
        # an id field or an element of a list of instances
        if (ID_KEYS.match(key) or (kind == "item" and "instance" in key)) and str(value) in hidden_ids:
            faults.append(f"identifier {value} under {key!r}")
        if isinstance(value, int) and _is_count(path, kind, not_counts) and value > len(visible):
            faults.append(f"count {value} under {'.'.join(path)!r} is more than the {len(visible)} instances in scope")
    return faults


def _with_scope(path, request, label):
    """The same request with the interface's `?scope=<label>`."""
    request = dict(request)
    query = request.get("query_string")
    if isinstance(query, dict):
        request["query_string"] = {**query, "scope": label}
        return path, request
    if isinstance(query, str):
        # Werkzeug refuses a query in both the path and query_string: merge into the latter
        request["query_string"] = _replace_scope(query, label)
        return path, request
    # Flask reads the first ?scope=: one already in the path is replaced, never followed by a second
    base, _, query = path.partition("?")
    return f"{base}?{_replace_scope(query, label)}", request


def _replace_scope(query, label):
    pairs = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True) if k != "scope"]
    return urlencode(pairs + [("scope", label)])


def assert_no_leak(client, path, method="GET", label=None, role="fleet_viewer", not_counts=(), not_ids=(),
                   **request):
    """Play `path` as a `role` limited to `label` (by default one that splits the fleet) and check the answer.

    `not_counts`: key names whose integers, and those of everything under them, are not counts of instances
    (`certificates_total`, `by_severity`, `cas`); identifiers under them are still checked.
    `not_ids`: key names whose own dictionary keys are buckets, not instance ids (`{"30": 2}`); the values
    under those keys are still checked. `"data"` (or `""` for the top) also exempts a bare list answer."""
    not_counts, not_ids = frozenset(not_counts), frozenset(not_ids)
    app = client.application
    with app.app_context():
        with db.engine_of(app).connect() as conn:
            fleet = rbac.fleet(conn)
    label = label or _split_label(fleet)
    oid = _probe_operator(app, role, label)
    visible = {i.id for i in fleet.values() if label in i.labels}

    # every label is replayed as ?scope=; one carried only outside the scope also answers as a label nobody has
    all_labels = sorted({label for i in fleet.values() for label in i.labels})
    hidden_labels = set(all_labels) - {label for i in fleet.values() if i.id in visible for label in i.labels}

    points = policy.points(app)
    loader, had, saved = points.operator_loader, ENVIRON_KEY in client.environ_base, client.environ_base.get(ENVIRON_KEY)
    policy.set_operator_loader(app, _environ_loader)
    client.environ_base[ENVIRON_KEY] = FakeOperator(id=oid, role=role)
    try:
        resp = client.open(path, method=method, **request)
        replays = []
        for chosen in [UNKNOWN_LABEL, *all_labels]:
            replay_path, replay_request = _with_scope(path, request, chosen)
            replays.append((chosen, client.open(replay_path, method=method, **replay_request)))
    finally:
        points.operator_loader = loader
        if had:
            client.environ_base[ENVIRON_KEY] = saved
        else:
            client.environ_base.pop(ENVIRON_KEY, None)

    assert 200 <= resp.status_code < 300, f"{method} {path} answered {resp.status_code}: the probe cannot judge it"
    faults = _faults(resp, fleet, visible, not_counts, not_ids)
    unknown_status = replays[0][1].status_code
    for chosen, replay in replays:
        faults += [f"{fault} with ?scope={chosen}" for fault in _faults(replay, fleet, visible, not_counts, not_ids)]
        if (chosen == UNKNOWN_LABEL or chosen in hidden_labels) and replay.status_code != unknown_status:
            faults.append(f"?scope={chosen} answered {replay.status_code}, an unknown label {unknown_status}")
    assert not faults, f"{method} {path} shows what is outside the scope of {label!r}: {', '.join(faults)}"
