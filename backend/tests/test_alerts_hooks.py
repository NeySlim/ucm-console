"""The callbacks of a real collector poll: one instant for all, in the order posture then alerts."""
from tests.support.alerts import live
from tests.support.collector import poll
from ucm_console.alerts.hook import step_alerts
from ucm_console.collector import hooks

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def test_one_poll_instant_for_every_callback(admin, fake_instance, enrolled, collector, auth):
    # the clock moves between the posture and the alerts: the alerts still read the poll's instant
    def tic(instance, state, outcome):
        auth.clock.advance(1)

    hooks._CALLBACKS.insert(hooks._CALLBACKS.index(step_alerts), tic)
    try:
        for _ in range(3):
            poll(collector, enrolled)
            auth.clock.advance(60)
    finally:
        hooks.remove(tic)
    assert [a["nature"] for a in live(admin.env.app, enrolled)]
