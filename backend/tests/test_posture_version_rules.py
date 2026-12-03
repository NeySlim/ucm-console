"""Versions behind: builds of the same Major; another Major, a pre-release, an unreadable version."""
import pytest

from tests.support.posture import data, judge, verdict, view


def _version(running, current, channel="stable"):
    posture = judge(view(answer=data(version=running, update_channel=channel)), current={channel: current})
    return posture["dimensions"]["version"]


@pytest.mark.parametrize("running,expected,behind", [
    ("3.5", "ok", 0), ("3.4", "watch", 1), ("3.3", "action", 2), ("3.1", "action", 4)])
def test_builds_behind_in_the_same_major(running, expected, behind):
    found = _version(running, "3.5")
    assert found["verdict"] == expected
    assert found["params"]["behind"] == behind and found["params"]["current"] == "3.5"


def test_other_major_is_action():
    found = _version("3.9", "4.0")
    assert (found["verdict"], found["code"]) == ("action", "version_older_major")
    assert _version("3.0", "4.9")["verdict"] == "action"


def test_instance_ahead_is_ok():
    assert _version("3.6", "3.5")["verdict"] == "ok"
    assert (_version("4.0", "3.9")["verdict"], _version("4.0", "3.9")["code"]) == ("ok", "version_ahead")


def test_pre_release_counts_as_the_previous_build():
    for running in ("3.5-rc1", "3.5-dev"):
        found = _version(running, "3.5")
        assert (found["verdict"], found["params"]["behind"]) == ("watch", 1), running
    found = _version("v3.4", "3.5")
    assert (found["verdict"], found["params"]["behind"]) == ("watch", 1)
    assert _version("3.5-rc1", "3.7")["verdict"] == "action"


def test_older_pre_release_with_no_build_gap_is_watch():
    found = _version("3.6-rc1", "3.6-rc2", channel="rc")
    assert (found["verdict"], found["code"]) == ("watch", "version_older_pre_release")
    assert _version("3.6-rc2", "3.6-rc2", channel="rc")["verdict"] == "ok"


@pytest.mark.parametrize("running", ["three", "3", "3.5.1", "3.5-beta", "", None, 35])
def test_unreadable_version_is_unread(running):
    assert verdict(judge(view(answer=data(version=running))), "version") == ("unread", "version_unreadable")
