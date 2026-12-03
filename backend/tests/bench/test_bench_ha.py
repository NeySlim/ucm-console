"""A cluster is one instance with its nodes; a node stopped cleanly leaves the count, a node killed turns stale."""
import time

from tests.bench import ucm


def _nodes(view):
    return {n["node_id"]: n for n in view["data"]["mode"]["nodes"] or ()}


def _enrolled(bench, console):
    shown = console.added("ha", bench.url("ha"), bench.key("ha", "instance"))
    assert shown["ha"] is True
    assert console.poll(shown["id"]).state == "up"
    return shown


def test_cluster_is_one_instance_with_two_nodes(bench, console):
    shown = _enrolled(bench, console)
    assert sorted(_nodes(console.state(shown["id"]))) == ["ha-1", "ha-2"]
    # a node reached on its own address reports the cluster's instance_id: the same instance
    node_url = bench.instance("ha")["nodes"][0]
    again = console.add("ha node", node_url, bench.key("ha", "instance"))
    assert again.status_code == 409, again.get_json()
    assert again.get_json()["error"]["instance"]["id"] == shown["id"]
    assert console.instances()["total"] == 1


def test_cleanly_stopped_node_is_out_of_the_count(bench, console, channel):
    shown = _enrolled(bench, console)
    channel.stop("ha-2")
    try:
        deadline = time.time() + 120
        while True:
            outcome = console.poll(shown["id"])
            view = console.state(shown["id"])
            node = _nodes(view).get("ha-2")
            if node is None or node["stopped"] or time.time() > deadline:
                break
            time.sleep(5)
        assert node is None or node["stopped"] is True, node
        assert not any(n["stale"] for n in _nodes(view).values())
        # still reachable through the balancer, and in order, as UCM's own /health says
        assert (outcome.state, outcome.cause) == ("up", "ok")
        status, health = ucm.health(bench.url("ha"))
        assert status == 200 and not health["cluster"]["stale"], health.get("cluster")
    finally:
        channel.start("ha-2")


def test_killed_node_turns_stale_and_watch(bench, console, channel):
    shown = _enrolled(bench, console)
    channel.kill("ha-2")
    time.sleep(10)   # the balancer's checks (2 s, three failures) take the node out
    seen = []
    # UCM counts a node stale from its third missed heartbeat (about 3 minutes) until the 15th
    deadline = time.time() + 9 * 60
    while time.time() < deadline:
        outcome = console.poll(shown["id"])
        seen.append(outcome.state)
        node = _nodes(console.state(shown["id"])).get("ha-2")
        if node and node["stale"]:
            break
        time.sleep(15)
    assert node and node["stale"] is True, (seen, node)
    # never unreachable: the other node answers all along
    assert "down" not in seen and set(seen) <= {"up", "degraded"}, seen
    view = console.state(shown["id"])
    assert (view["state"], view["cause"]) == ("degraded", "nodeLate")
    status, health = ucm.health(bench.url("ha"))
    assert status == 200 and health["cluster"]["stale"], health.get("cluster")
