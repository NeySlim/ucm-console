"""Removal asks the instance to revoke the console's key; the key no longer opens anything afterwards."""
import pytest

from tests.bench import ucm
from ucm_console.instance_client import InstanceError, errors


def _removed(bench, console, name):
    shown = console.added(name, bench.url(name), bench.key(name, "spare2"))
    resp = console.remove(shown["id"], name)
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["data"]["revocation"] == "revoked"
    assert console.instances()["total"] == 0
    return shown


def _refused(bench, name):
    with pytest.raises(InstanceError) as caught:
        bench.client.verify_key(bench.target(name, "spare2"))
    assert caught.value.code == errors.UNAUTHORIZED


def test_removal_revokes_the_key_on_the_instance(bench, console):
    _removed(bench, console, "stable")
    _refused(bench, "stable")


def test_removal_on_recent_instance_leaves_a_revoked_row(bench, console):
    _removed(bench, console, "next")
    _refused(bench, "next")
    status, payload = ucm.key_row(bench.url("next"), bench.key("next", "observer"), bench.key_id("next", "spare2"))
    assert status == 200, payload
    assert payload["data"]["is_active"] is False
