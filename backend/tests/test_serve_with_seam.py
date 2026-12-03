"""The control channel of the E2E fake instances (tests/support/serve_with_seam.py)."""
import threading
import time

import pytest

from ucm_console.instance_client import InstanceError
from tests.support.fake_instance import FakeInstance
from tests.support.serve_with_seam import _fake, _serve_control, apply

pytest_plugins = ("tests.support.loopback",)


def test_each_fake_reports_an_instance_id_of_its_own():
    _, one = _fake("one.example.com")
    _, two = _fake("two.example.com")
    try:
        assert one.behaviour["set"]["instance_id"] != two.behaviour["set"]["instance_id"]
    finally:
        one.stop()
        two.stop()


def test_control_commands_change_the_fake():
    fake = FakeInstance(("a.example.com",))
    fakes = {"a.example.com": fake}
    before = (fake.certificate.sha256, fake.certificate.spki_sha256)
    answer = apply(fakes, "new-cert a.example.com")
    assert answer == f"ok {fake.certificate.sha256} {fake.certificate.spki_sha256}"
    assert (fake.certificate.sha256, fake.certificate.spki_sha256) != before
    assert apply(fakes, "scopes a.example.com read:instance,write:apikeys") == "ok"
    assert fake.permissions == ("read:instance", "write:apikeys")
    assert apply(fakes, "identity a.example.com 0f0f") == "ok"
    assert fake.behaviour["set"]["instance_id"] == "0f0f"
    assert apply(fakes, "auth-count a.example.com") == "ok 0"
    assert apply(fakes, "new-cert b.example.com").startswith("refused")
    assert apply(fakes, "scopes a.example.com").startswith("refused")


def test_control_channel_answers_each_request(tmp_path):
    fake = FakeInstance(("a.example.com",))
    threading.Thread(target=_serve_control, args=(tmp_path, {"a.example.com": fake}), daemon=True).start()
    (tmp_path / "1.part").write_text("auth-count a.example.com\n")
    (tmp_path / "1.part").rename(tmp_path / "1.req")
    done = tmp_path / "1.done"
    for _ in range(50):
        if done.exists():
            break
        time.sleep(0.1)
    assert done.read_text() == "ok 0\n"
    assert not (tmp_path / "1.req").exists()


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]"])
def test_an_address_typed_meets_the_guard_through_the_seam(host, fake_instance, seam_client):
    """The E2E types the fake's own loopback address: the guard refuses it before any connection."""
    with pytest.raises(InstanceError) as err:
        seam_client.probe(f"https://{host}:{fake_instance.port}")
    assert err.value.code == "forbiddenAddress"
    assert fake_instance.settled_connections() == []
