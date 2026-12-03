"""The rows go with their instance, by the base itself, on both engines."""
from tests.support.aggregates import put, rows

pytest_plugins = ("tests.support.loopback", "tests.support.inventory")


def test_rows_go_with_their_instance(admin, fake_instance):
    data = admin.added(fake_instance)
    put(admin.env.app, data["id"], "2027-01-15")
    put(admin.env.app, data["id"], "2027-01-16")
    assert len(rows(admin.env.app)) == 2
    assert admin.remove(data["id"], "pki").status_code == 200
    assert rows(admin.env.app) == []
