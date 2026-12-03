"""Nodes of a cluster: a silent node is watched, a node stopped cleanly is out of the count, unread is never ok."""
from tests.support.posture import data, ha, judge, verdict, view


def test_stale_node_is_watch():
    # the collector calls a cluster with a silent node degraded
    posture = judge(view("degraded", answer=data(mode=ha((False, False), (False, False), (False, True)))))
    assert verdict(posture, "availability") == ("watch", "nodes_not_answering")
    assert posture["dimensions"]["availability"]["params"] == {"answering_nodes": 2, "nodes": 3}


def test_stopped_node_is_a_clean_stop_out_of_the_count():
    posture = judge(view("up", answer=data(mode=ha((False, False), (False, False), (True, False)))))
    assert verdict(posture, "availability") == ("ok", "up")
    assert posture["dimensions"]["availability"]["params"] == {"answering_nodes": 2, "nodes": 2}
    # a stopped node is never stale for UCM; one that says both is still out of the count
    posture = judge(view("up", answer=data(mode=ha((False, False), (True, True)))))
    assert posture["dimensions"]["availability"]["params"] == {"answering_nodes": 1, "nodes": 1}


def test_cluster_with_unread_nodes_is_never_ok():
    for mode in ({"ha": True, "node_id": "n0", "nodes": None}, {"ha": True, "node_id": "n0", "nodes": []}, None):
        posture = judge(view("up", answer=data(mode=mode)))
        assert verdict(posture, "availability") == ("unread", "nodes_not_read"), mode
        assert posture["worst"] != "ok"


def test_cluster_without_a_counted_node_is_never_ok():
    every_node_stopped = data(mode=ha((True, False), (True, False)))
    no_node_object = data(mode={"ha": True, "node_id": "n0", "nodes": ["n0", 1]})
    for answer in (every_node_stopped, no_node_object):
        posture = judge(view("up", answer=answer))
        assert verdict(posture, "availability") == ("unread", "nodes_not_read")
        assert posture["worst"] != "ok"
