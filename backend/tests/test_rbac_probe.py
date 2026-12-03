"""The leak probe that every fleet route goes through: it must catch a route that shows what is outside the scope."""
import pytest
from flask import g, jsonify, request
from sqlalchemy import text

from tests.support.fleet import FLEET, add_routes, create_fleet
from tests.support.scope_probe import assert_no_leak
from ucm_console import db, policy
from ucm_console.http import ok
from ucm_console.rbac import instances_in_view, visible_instances

# a hidden instance whose name JSON escapes (\u00eb): the probe compares decoded text
UNICODE = (6, "zo\u00eb-labo", "https://zoe.example.test", ("env:lab",))
PROBED = FLEET + (UNICODE,)

FAULTY = {
    "names": lambda: ok([{"name": name} for _, name, _, _ in PROBED]),
    "addresses": lambda: ok({"links": [url for _, _, url, _ in PROBED]}),
    "ids": lambda: ok({"instance_ids": [i for i, _, _, _ in PROBED]}),
    "instance_list": lambda: ok({"instances": [i for i, _, _, _ in PROBED]}),
    "nested_ids": lambda: ok({"rows": [{"id": i} for i, _, _, _ in PROBED]}),
    "total": lambda: ok({"items": [], "total": len(PROBED)}),
    "count": lambda: ok({"instances": {"answering": 2, "total": len(PROBED)}}),
    "csv": lambda: ("id,name\n1,alpha-prod\n3,charlie-lab\n", 200, {"Content-Type": "text/csv"}),
    # a count under the scope's size but over it, not the whole fleet
    "total_over_scope": lambda: ok({"items": [], "total": 3}),
    "count_over_scope": lambda: ok({"count": 3}),
    "by_bucket": lambda: ok({"by_state": {"ok": 1, "down": 3}}),
    "bare_ids": lambda: ok({"ids": [1, 3]}),
    "bare_list_under_data": lambda: ok([1, 3, 4]),
    "bare_list_top_level": lambda: jsonify([1, 3, 4]),
    "bare_string_ids": lambda: ok(["1", "3", "4"]),
    "instance_path": lambda: ok({"links": ["/ui/instances/4"]}),
    "header_total": lambda: (jsonify({"data": []}), 200, {"X-Total-Count": "6"}),
    "header_link": lambda: (jsonify({"data": []}), 200, {"Link": "</api/v1/instances/3>; rel=next"}),
    "unicode_name": lambda: ok([{"name": UNICODE[1]}]),
    "keyed_by_id": lambda: ok({"by_instance": {"1": "up", "3": "down"}}),
    "keyed_any_key": lambda: ok({"states": {"1": "up", "3": "down"}}),
    "keyed_under_data": lambda: ok({"1": "up", "3": "down"}),
    "keyed_top_level": lambda: jsonify({"1": "up", "3": "down"}),
    "scope_parameter": lambda: ok([{"id": i} for i in _labelled(request.args.get("scope"))]),
    "mixed_label": lambda: ok([{"id": i} for i in _mixed(request.args.get("scope"))]),
}


def _labelled(label):
    """Fault: the chosen label taken from the whole fleet, not crossed with the scope."""
    if not label:
        return visible_instances(g.operator)
    with db.engine().connect() as conn:
        return [i for (i,) in conn.execute(text("SELECT instance_id FROM instance_labels WHERE label = :l "
                                                "ORDER BY instance_id"), {"l": label})]


def _mixed(label):
    """Fault: a label that touches the scope opens every instance carrying it, in scope or not."""
    ids = visible_instances(g.operator)
    if not label:
        return ids
    holders = _labelled(label)
    return holders if set(holders) & set(ids) else []


def _scoped():
    ids = visible_instances(g.operator)
    return ok({"instances": [{"id": i} for i in ids], "total": len(ids)})


def _in_view():
    ids = instances_in_view(g.operator, request.args.get("scope"))
    return ok({"instances": [{"id": i} for i in ids], "total": len(ids)})


def _add(app, name, view):
    app.add_url_rule(f"/api/v1/test-probe/{name}", f"probe_{name}",
                     policy.policy(action=f"test.probe.{name}", role="fleet_viewer", scope="fleet")(view))


@pytest.fixture
def probed(app):
    create_fleet(app, PROBED)
    add_routes(app)
    for name, view in FAULTY.items():
        _add(app, name, view)
    _add(app, "scoped", _scoped)
    _add(app, "in_view", _in_view)
    _add(app, "bare_scoped", lambda: ok(visible_instances(g.operator)))
    return app


@pytest.mark.parametrize("name", sorted(FAULTY))
def test_probe_catches_a_leaking_route(probed, name):
    client = probed.test_client()
    with pytest.raises(AssertionError, match="outside the scope"):
        assert_no_leak(client, f"/api/v1/test-probe/{name}", label="env:production")


def test_probe_passes_a_scoped_route(probed):
    client = probed.test_client()
    for label in ("env:production", "env:lab", "client:acme", None):
        assert_no_leak(client, "/api/v1/test-probe/scoped", label=label)
        assert_no_leak(client, "/api/v1/test-probe/in_view", label=label)
        assert_no_leak(client, "/api/v1/test-probe/bare_scoped", label=label)
    # the probe leaves the app as it found it: no operator for a client without one
    assert client.get("/api/v1/test-probe/scoped").status_code == 401


def test_probe_refuses_a_route_it_cannot_judge(probed):
    client = probed.test_client()
    with pytest.raises(AssertionError, match="answered 404"):
        assert_no_leak(client, "/api/v1/test-probe/nowhere")


def test_keys_named_not_counts_are_not_read_as_instance_counts(probed):
    rows = lambda: ok({"items": [{"id": 1, "certificates_total": 12}],  # noqa: E731
                       "by_severity": {"critical": 9}, "total": 1})
    leaky = lambda: ok({"items": [{"id": 1, "certificates_total": 12}], "total": 6})  # noqa: E731
    _add(probed, "rows", rows)
    _add(probed, "rows_leaky", leaky)
    client = probed.test_client()
    with pytest.raises(AssertionError, match="certificates_total"):
        assert_no_leak(client, "/api/v1/test-probe/rows", label="env:production")
    assert_no_leak(client, "/api/v1/test-probe/rows", label="env:production",
                   not_counts=("certificates_total", "by_severity"))
    # an excluded key leaves the other counts checked
    with pytest.raises(AssertionError, match="count 6"):
        assert_no_leak(client, "/api/v1/test-probe/rows_leaky", label="env:production",
                       not_counts=("certificates_total",))


@pytest.mark.parametrize("query", ["page=1", "page=1&scope=env:lab", {"page": "1"}])
def test_query_string_is_merged_with_the_scope(probed, query):
    client = probed.test_client()
    assert_no_leak(client, "/api/v1/test-probe/in_view", label="env:production", query_string=query)
    # the replay still names the label: the route that takes it from the whole fleet is caught
    with pytest.raises(AssertionError, match=r"with \?scope=env:lab"):
        assert_no_leak(client, "/api/v1/test-probe/scope_parameter", label="env:production", query_string=query)


def test_a_scope_in_the_path_is_replaced_by_the_replayed_one(probed):
    # Flask reads the first ?scope=: a second one appended to the path would never be seen
    client = probed.test_client()
    path = "/api/v1/test-probe/{}?page=1&scope=env:production"
    assert_no_leak(client, path.format("in_view"), label="env:production")
    with pytest.raises(AssertionError, match=r"with \?scope=env:lab"):
        assert_no_leak(client, path.format("scope_parameter"), label="env:production")


def test_keys_named_not_ids_hold_buckets_not_instances(probed):
    # {"3": …} under "expiring_within" is a number of days, not instance 3, which env:production hides
    _add(probed, "buckets", lambda: ok({"expiring_within": {"3": 0, "30": 0}, "total": 1}))
    _add(probed, "buckets_leaky", lambda: ok({"expiring_within": {"3": [{"id": 3}]}, "states": {"3": "up"}}))
    client = probed.test_client()
    with pytest.raises(AssertionError, match="identifier 3 as a key"):
        assert_no_leak(client, "/api/v1/test-probe/buckets", label="env:production")
    assert_no_leak(client, "/api/v1/test-probe/buckets", label="env:production", not_ids=("expiring_within",))
    # the ids under a bucket, and the keys elsewhere, are still read
    with pytest.raises(AssertionError) as caught:
        assert_no_leak(client, "/api/v1/test-probe/buckets_leaky", label="env:production",
                       not_ids=("expiring_within",))
    assert "identifier 3 under 'id'" in str(caught.value)
    assert "identifier 3 as a key under 'states'" in str(caught.value)
    assert "under 'expiring_within'" not in str(caught.value)


def test_not_ids_exempts_a_bare_list_of_other_numbers(probed):
    # [3, 30] is a list of day thresholds here, not instances 3 and 30
    _add(probed, "thresholds", lambda: ok([3, 30]))
    _add(probed, "thresholds_top", lambda: jsonify([3, 30]))
    client = probed.test_client()
    for name, key in (("thresholds", "data"), ("thresholds_top", "")):
        with pytest.raises(AssertionError, match="identifier 3 in a bare list"):
            assert_no_leak(client, f"/api/v1/test-probe/{name}", label="env:production")
        assert_no_leak(client, f"/api/v1/test-probe/{name}", label="env:production", not_ids=(key,))
