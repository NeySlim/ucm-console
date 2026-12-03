"""How the console reads its key, on each generation of UCM: verify and its own row (3.5 and later), verify and
the list searched by the key's prefix (3.1 to 3.4)."""
import pytest

from tests.bench import ucm
from ucm_console.instance_client.client import KEYS_PATH, LEGACY, RECENT, VERIFY_PATH


def test_recent_instance_key_is_read_through_verify_and_own_row(bench, sent):
    target = bench.target("next", "instance")
    reading = bench.client.read_key(target)
    key_id = bench.key_id("next", "instance")
    assert reading.generation == RECENT
    assert reading.found and reading.key_id == key_id
    assert target.api_key.startswith(reading.key_prefix)
    assert reading.scopes == ("read:instance",)
    assert reading.expires_at is not None
    assert sent == [("GET", VERIFY_PATH), ("GET", f"{KEYS_PATH}/{key_id}")]


def test_recent_instance_refuses_the_key_list(bench):
    target = bench.target("next", "instance")
    status, _ = ucm.call(target.url, "GET", KEYS_PATH, target.api_key)
    assert status == 403
    listing = bench.client.list_keys_legacy(target)
    assert listing.forbidden is True and listing.rows is None


@pytest.mark.parametrize("name", ["old", "stable"])
def test_legacy_instance_key_is_read_through_the_list(bench, sent, name):
    target = bench.target(name, "instance")
    reading = bench.client.read_key(target)
    assert reading.generation == LEGACY
    assert reading.found and reading.key_id == bench.key_id(name, "instance")
    assert target.api_key.startswith(reading.key_prefix)
    assert reading.scopes == ("read:instance",)
    assert reading.list_forbidden is False
    assert sent == [("GET", VERIFY_PATH), ("GET", KEYS_PATH)]


@pytest.mark.parametrize("name", ["old", "stable", "pg", "ha", "next"])
def test_generation_detection_on_each_instance(bench, name):
    # the expected generation comes from the plan's image, the detected one from the answer of verify
    assert bench.client.verify_key(bench.target(name, "instance")).generation == bench.generation(name)
