"""The current version of the fleet: per channel, the highest announced, else the highest running; form checked."""
import pytest

from tests.support.posture import NOW, data, fleet_states, put_state, scoped_viewer
from ucm_console.collector.scheduler import PERIOD
from ucm_console.posture.release import current_versions


def _answer(version, channel="stable", latest=None):
    return data(version=version, update_channel=channel, **{"update.latest_version": latest,
                                                            "update.available": latest is not None})


def test_highest_announced_per_channel():
    current, flagged = current_versions([
        (1, _answer("3.4", latest="3.6")), (2, _answer("3.5", latest="3.7")), (3, _answer("3.5", latest="v3.6")),
        (4, _answer("3.7-rc1", channel="rc", latest="3.8-rc2")), (5, _answer("3.7-rc1", channel="rc",
                                                                             latest="3.8-rc1"))])
    assert current == {"stable": {"version": "3.7", "source": "announced", "instance_id": 2},
                       "rc": {"version": "3.8-rc2", "source": "announced", "instance_id": 4}}
    assert flagged == []
    # an announcement wins over a higher running version of the same channel
    current, _ = current_versions([(1, _answer("3.9")), (2, _answer("3.5", latest="3.6"))])
    assert current["stable"] == {"version": "3.6", "source": "announced", "instance_id": 2}


def test_malformed_version_is_ignored_and_flagged():
    current, flagged = current_versions([
        (1, _answer("3.5", latest="3.7")), (2, _answer("3.5", latest="99.1.2")), (3, _answer("3.5", latest="latest")),
        (4, _answer("v3.x"))])
    assert current["stable"] == {"version": "3.7", "source": "announced", "instance_id": 1}
    assert flagged == [{"instance_id": 2, "field": "update.latest_version", "value": "99.1.2"},
                       {"instance_id": 3, "field": "update.latest_version", "value": "latest"},
                       {"instance_id": 4, "field": "version", "value": "v3.x"}]


def test_fallback_to_running_versions():
    current, _ = current_versions([(1, _answer("3.4")), (2, _answer("3.5")), (3, _answer("3.5-rc2", channel="rc")),
                                   (4, _answer("bogus", latest="also bogus"))])
    assert current == {"stable": {"version": "3.5", "source": "running", "instance_id": 2},
                       "rc": {"version": "3.5-rc2", "source": "running", "instance_id": 3}}


@pytest.fixture
def versions(auth, fleet):
    auth.clock.t = NOW
    auth.set(PERIOD, 3600)
    fleet_states(fleet)
    # the source of the stable channel is charlie-lab (3), outside env:production; delta-staging is malformed
    put_state(fleet, 3, answer=_answer("3.5", latest="3.6"))
    put_state(fleet, 4, answer=_answer("3.5", latest="nope"))
    return fleet


def test_source_is_named_only_inside_scope(auth, versions):
    production = scoped_viewer(auth, "pat", ["env:production"])
    body = production.get("/api/v1/posture/versions").get_json()["data"]
    # computed on the whole fleet, the source left unnamed
    assert body["current"] == {"stable": {"version": "3.6", "source": "announced", "instance_id": None,
                                          "name": None}}
    assert body["flagged"] == []
    assert {r["instance_id"]: r["verdict"] for r in body["versions"]} == {1: "watch", 2: "watch"}
    lab = scoped_viewer(auth, "lou", ["env:lab", "env:staging"])
    body = lab.get("/api/v1/posture/versions").get_json()["data"]
    assert body["current"]["stable"] == {"version": "3.6", "source": "announced", "instance_id": 3,
                                         "name": "charlie-lab"}
    assert body["flagged"] == [{"instance_id": 4, "name": "delta-staging", "field": "update.latest_version",
                                "value": "nope"}]
    # the instance page names it under the same rule
    page = production.get("/api/v1/posture/instances/1").get_json()["data"]
    assert page["current_versions"]["stable"]["instance_id"] is None
