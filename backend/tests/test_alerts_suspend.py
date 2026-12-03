"""A suspended instance is not polled again: the link cause of its state opens its alert at the first read."""
from tests.support.alerts import alerts, live
from tests.support.collector import poll, state
from tests.support.fake_instance import make_certificate

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def _link(app, ident):
    return [a for a in live(app, ident) if a["dimension"] == "link"]


def test_tls_mismatch_opens_its_alert_at_the_first_poll(admin, fake_instance, enrolled, collector):
    poll(collector, enrolled)
    fake_instance.set_certificate(make_certificate())
    poll(collector, enrolled)
    assert state(admin.env.app, enrolled)["state"] == "tls_mismatch"
    [alert] = _link(admin.env.app, enrolled)
    assert (alert["nature"], alert["severity"], alert["state"], alert["concordant_reads"]) == (
        "link_tls_mismatch", "action", "open", 1)


def test_identity_change_opens_its_alert_at_the_first_poll(admin, fake_instance, enrolled, collector):
    poll(collector, enrolled)
    fake_instance.respond(set={"instance_id": "f" * 32})
    poll(collector, enrolled)
    assert state(admin.env.app, enrolled)["state"] == "identity_changed"
    [alert] = _link(admin.env.app, enrolled)
    assert (alert["nature"], alert["state"], alert["concordant_reads"]) == ("link_identity_changed", "open", 1)


def test_a_mismatch_back_after_confirmation_takes_up_the_same_alert(admin, fake_instance, enrolled, collector):
    app, clock = admin.env.app, admin.env.clock
    poll(collector, enrolled)
    renewed = make_certificate()
    fake_instance.set_certificate(renewed)
    poll(collector, enrolled)
    [alert] = _link(app, enrolled)
    assert admin.browser.post(f"/api/v1/alerts/{alert['id']}/acknowledge").status_code == 200
    resp = admin.browser.post(f"/api/v1/instances/{enrolled}/trust", json={"fingerprint": renewed.sha256},
                              headers=admin.code())
    assert resp.status_code == 200, resp.get_json()
    # the confirmation alone closes nothing
    assert [a["id"] for a in _link(app, enrolled)] == [alert["id"]]
    clock.advance(60)
    poll(collector, enrolled)
    assert state(app, enrolled)["state"] == "up"
    fake_instance.set_certificate(make_certificate())
    clock.advance(60)
    poll(collector, enrolled)
    assert state(app, enrolled)["state"] == "tls_mismatch"
    [again] = _link(app, enrolled)
    assert (again["id"], again["state"]) == (alert["id"], "acknowledged")


def test_three_clean_reads_after_confirmation_close_it(admin, fake_instance, enrolled, collector):
    app, clock = admin.env.app, admin.env.clock
    poll(collector, enrolled)
    renewed = make_certificate()
    fake_instance.set_certificate(renewed)
    poll(collector, enrolled)
    [alert] = _link(app, enrolled)
    resp = admin.browser.post(f"/api/v1/instances/{enrolled}/trust", json={"fingerprint": renewed.sha256},
                              headers=admin.code())
    assert resp.status_code == 200, resp.get_json()
    for read in range(3):
        assert [a["id"] for a in _link(app, enrolled)] == [alert["id"]], read
        clock.advance(60)
        poll(collector, enrolled)
    assert [a["state"] for a in alerts(app, enrolled) if a["id"] == alert["id"]] == ["closed"]
