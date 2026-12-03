"""A changed certificate or identity stops every request until a console_admin confirms; a null identity does not."""
from tests.support.collector import poll, state, state_requests, transitions
from tests.support.fake_instance import make_certificate

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def _periods(collector, clock, count=3):
    """Let the scheduler run `count` periods (and a backoff): every instance it would poll is polled."""
    for _ in range(count):
        collector.step()
        clock.advance(1000)
        collector.step()
        assert collector.drain(10)


def test_tls_mismatch_sends_nothing_authenticated(admin, fake_instance, enrolled, collector):
    poll(collector, enrolled)
    fake_instance.set_certificate(make_certificate())
    seen = len(fake_instance.settled_connections(0))
    _periods(collector, admin.env.clock, 1)
    assert state(admin.env.app, enrolled)["state"] == "tls_mismatch"
    after_mismatch = fake_instance.settled_connections(0.2)
    # the handshake that found the mismatch, and not one byte after it
    assert len(after_mismatch) == seen + 1 and after_mismatch[-1].bytes_after_handshake == 0
    _periods(collector, admin.env.clock, 3)
    assert len(fake_instance.settled_connections(0.2)) == seen + 1
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert view["suspended"] is True and view["state"] == "tls_mismatch"


def test_identity_change_suspends(admin, fake_instance, enrolled, collector):
    poll(collector, enrolled)
    fake_instance.respond(set={"instance_id": "f" * 32})
    _periods(collector, admin.env.clock, 1)
    assert state(admin.env.app, enrolled)["state"] == "identity_changed"
    asked = len(fake_instance.settled_connections(0.2))
    _periods(collector, admin.env.clock, 3)
    assert len(fake_instance.settled_connections(0.2)) == asked
    assert transitions(admin.env.app, enrolled)[-1]["cause"] == "identityChanged"
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert view["suspended"] is True


def test_null_instance_id_is_unconfirmed_not_suspended(admin, fake_instance, enrolled, collector):
    fake_instance.respond(set={"instance_id": None})
    poll(collector, enrolled)
    kept = state(admin.env.app, enrolled)
    assert (kept["state"], kept["identity"]) == ("up", "unconfirmed")
    before = len(state_requests(fake_instance))
    _periods(collector, admin.env.clock, 2)
    assert len(state_requests(fake_instance)) >= before + 2
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert (view["identity"], view["suspended"]) == ("unconfirmed", False)
    fake_instance.respond()
    _periods(collector, admin.env.clock, 1)
    assert state(admin.env.app, enrolled)["identity"] == "confirmed"


def test_polling_resumes_after_confirmation(admin, fake_instance, enrolled, collector):
    poll(collector, enrolled)
    renewed = make_certificate()
    fake_instance.set_certificate(renewed)
    _periods(collector, admin.env.clock, 1)
    assert state(admin.env.app, enrolled)["state"] == "tls_mismatch"
    resp = admin.browser.post(f"/api/v1/instances/{enrolled}/trust", json={"fingerprint": renewed.sha256},
                              headers=admin.code())
    assert resp.status_code == 200, resp.get_json()
    _periods(collector, admin.env.clock, 1)
    assert state(admin.env.app, enrolled)["state"] == "up"

    fake_instance.respond(set={"instance_id": "e" * 32})
    _periods(collector, admin.env.clock, 1)
    assert state(admin.env.app, enrolled)["state"] == "identity_changed"
    resp = admin.browser.post(f"/api/v1/instances/{enrolled}/identity", json={"instance_id": "e" * 32},
                              headers=admin.code())
    assert resp.status_code == 200, resp.get_json()
    _periods(collector, admin.env.clock, 1)
    assert state(admin.env.app, enrolled)["state"] == "up"
    assert [t["to_state"] for t in transitions(admin.env.app, enrolled)] == [
        "up", "tls_mismatch", "up", "identity_changed", "up"]
