"""Fixtures of the collector tests: an instance enrolled through the real routes, a collector on the test clock."""
import pytest

from ucm_console.auth.guard import IDLE_MINUTES

from .collector import make_collector


@pytest.fixture
def enrolled(admin, fake_instance):
    """The fake instance enrolled through the real routes; its console id. The test clock moves by hours: the
    admin's session lasts the longest idle time the setting admits."""
    admin.env.set(IDLE_MINUTES, 1440)
    return admin.added(fake_instance)["id"]


@pytest.fixture
def collector(app, auth, enrolled):
    c = make_collector(app, auth.clock)
    yield c
    c.close()
