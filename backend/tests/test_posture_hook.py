"""The posture registers on the collector: each written poll records the instance's causes."""
from sqlalchemy import text

from tests.support.collector import poll
from ucm_console import db

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")


def test_a_poll_records_the_causes(admin, fake_instance, enrolled, collector):
    poll(collector, enrolled)
    with db.engine_of(admin.env.app).connect() as conn:
        found = conn.execute(text("SELECT dimension, nature, verdict FROM causes WHERE instance_id = :i "
                                  "AND closed_at IS NULL ORDER BY dimension, nature"), {"i": enrolled}).all()
    # the recorded answer holds a CA within 90 days
    assert ("expiry", "ca_expiring_critical", "action") in [tuple(r) for r in found]
