"""An alert holds codes and instants, never a text an instance sent."""
import json

from sqlalchemy import text

from tests.support.collector import poll
from ucm_console import db

pytest_plugins = ("tests.support.loopback", "tests.support.inventory", "tests.support.collector_fixtures")

MARK = "MARK-7f3a-from-the-instance"


def test_alert_holds_no_instance_text(admin, fake_instance, enrolled, collector, app, auth):
    failed = {"last_outcome": "failed", "scheduled": True, "last_archive_at": None, "last_outcome_at": None}
    fake_instance.respond(set={"backup": failed, "health": {
        "status": "degraded", "maintenance": None,
        "checks": {"database": {"status": "error", "message": MARK}, "filesystem": {"status": "ok"}}}})
    for _ in range(3):
        admin.env.clock.advance(60)
        poll(collector, enrolled)
    with db.engine_of(app).connect() as conn:
        dump = {t: [dict(r) for r in conn.execute(text(f"SELECT * FROM {t}")).mappings()]
                for t in ("alerts", "alert_reads")}
    assert "backup_failed" in [a["nature"] for a in dump["alerts"]]
    assert MARK not in json.dumps(dump)
    for path in ("/api/v1/alerts?state=all", "/api/v1/alerts/count"):
        resp = admin.browser.get(path)
        assert resp.status_code == 200 and MARK not in resp.get_data(as_text=True)
    assert "backup_failed" in [a["nature"] for a in admin.browser.get("/api/v1/alerts").get_json()["data"]["alerts"]]
