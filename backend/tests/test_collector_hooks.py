"""after_poll: every callback runs after a written poll, and one that fails spares the others."""
from tests.support.collector import poll
from ucm_console.collector import hooks

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def test_after_poll_callbacks_run_and_one_failure_spares_the_others(admin, fake_instance, enrolled, collector):
    seen = []

    def broken(instance, state, outcome):
        raise RuntimeError("a callback that fails")

    def recorder(instance, state, outcome):
        seen.append((instance, state, outcome.previous, outcome.cause, outcome.answered, outcome.changed))

    hooks.after_poll(broken)
    hooks.after_poll(recorder)
    try:
        poll(collector, enrolled)
        fake_instance.respond(status=401)
        admin.env.clock.advance(60)
        poll(collector, enrolled)
    finally:
        hooks.remove(broken)
        hooks.remove(recorder)
    instance = {"id": enrolled, "name": "pki"}
    assert seen == [(instance, "up", "pending", "ok", True, True),
                    (instance, "auth_failed", "up", "401", False, True)]
