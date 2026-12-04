"""A changed certificate or identity stops every request until a console_admin confirms; a null identity does not."""
import pytest
from sqlalchemy import text

from ucm_console import db

from tests.support.collector import instance, make_collector, poll, state, state_requests, transitions
from tests.support.fake_instance import make_certificate, state_answer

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


def test_identity_change_keeps_nothing_of_the_other_instance(admin, fake_instance, enrolled, collector):
    poll(collector, enrolled)
    kept, enrolled_row = state(admin.env.app, enrolled), instance(admin.env.app, enrolled)
    admin.env.clock.advance(60)
    with db.engine_of(admin.env.app).begin() as conn:
        # a value no certificate of this instance gives: the other instance's must not replace it
        conn.execute(text("UPDATE instance_state SET cert_expires_at = 12345 WHERE instance_id = :i"), {"i": enrolled})
    mode = state_answer("system_instance_ha")["mode"]
    fake_instance.respond(set={"instance_id": "f" * 32, "version": "9.9.9", "mode": mode})
    poll(collector, enrolled)
    after, row = state(admin.env.app, enrolled), instance(admin.env.app, enrolled)
    assert (after["state"], after["cause"], after["identity"]) == ("identity_changed", "identityChanged",
                                                                   "unconfirmed")
    assert (after["data"], after["last_answer_at"]) == (kept["data"], kept["last_answer_at"])
    assert after["cert_expires_at"] == 12345
    assert (row["version"], row["ha"]) == (enrolled_row["version"], enrolled_row["ha"]) != ("9.9.9", 1)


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


@pytest.mark.parametrize("unusable", ["g" * 65, "id\x07bell"], ids=["too_long", "unprintable"])
def test_unusable_instance_id_is_unconfirmed_not_suspended(admin, fake_instance, enrolled, collector, unusable):
    poll(collector, enrolled)
    assert state(admin.env.app, enrolled)["identity"] == "confirmed"
    fake_instance.respond(set={"instance_id": unusable})
    _periods(collector, admin.env.clock, 2)
    kept = state(admin.env.app, enrolled)
    assert (kept["state"], kept["identity"]) == ("up", "unconfirmed")
    view = admin.browser.get(f"/api/v1/instances/{enrolled}/state").get_json()["data"]
    assert (view["identity"], view["suspended"]) == ("unconfirmed", False)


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


def test_identity_learnt_at_the_first_answer_then_watched(admin, fake_instance, second_instance, app, auth):
    fake_instance.respond(set={"instance_id": None})
    ident = admin.added(fake_instance)["id"]
    assert instance(app, ident)["instance_id"] is None
    collector = make_collector(app, auth.clock)
    try:
        fake_instance.respond()
        poll(collector, ident)
        learnt = state_answer()["instance_id"]
        assert instance(app, ident)["instance_id"] == learnt
        assert (state(app, ident)["state"], state(app, ident)["identity"]) == ("up", "confirmed")
        fake_instance.respond(set={"instance_id": "f" * 32})
        poll(collector, ident)
        assert state(app, ident)["state"] == "identity_changed"
        assert instance(app, ident)["instance_id"] == learnt
    finally:
        collector.close()


def test_identity_of_another_instance_is_not_learnt(admin, fake_instance, second_instance, app, auth):
    taken = admin.added(fake_instance)["id"]
    second_instance.respond(set={"instance_id": None})
    ident = admin.added(second_instance, name="other", url="https://b.instance.test")["id"]
    collector = make_collector(app, auth.clock)
    try:
        second_instance.respond(set={"instance_id": instance(app, taken)["instance_id"]})
        poll(collector, ident)
        assert instance(app, ident)["instance_id"] is None
        assert (state(app, ident)["state"], state(app, ident)["identity"]) == ("up", "unconfirmed")
    finally:
        collector.close()


@pytest.mark.parametrize("reported", ["", "a" * 31 + "\u200b", "b" * 65])
def test_an_identity_the_operator_could_not_type_is_not_learnt(admin, fake_instance, app, auth, reported):
    fake_instance.respond(set={"instance_id": None})
    ident = admin.added(fake_instance)["id"]
    collector = make_collector(app, auth.clock)
    try:
        fake_instance.respond(set={"instance_id": reported})
        poll(collector, ident)
        assert instance(app, ident)["instance_id"] is None
        assert state(app, ident)["identity"] == "unconfirmed"
    finally:
        collector.close()
