"""Producing a report is audited; looking at its preview is not."""
import pytest

from tests.support import audit as journal
from tests.support.inventory import sign_in_admin
from tests.support.posture import scoped_viewer
from tests.support.reports import post, preview, seed


@pytest.fixture
def filled(auth, fleet):
    seed(fleet)
    return fleet


def _generated(app):
    return [e for e in journal.entries(app) if e["action"] == "report_generated"]


def test_generation_is_audited(auth, filled):
    viewer = scoped_viewer(auth, "vic", ["env:production"])
    assert post(viewer, "backup_evidence", "csv", period="2026-11", scope="env:production").status_code == 200
    assert post(viewer, "fleet_posture", "pdf").status_code == 200
    first, second = _generated(filled)
    assert (first["result"], first["actor"]) == ("ok", second["actor"])
    assert first["details"] == {"nature": "backup_evidence", "scope": "env:production", "period": "2026-11",
                                "format": "csv", "instances": 2}
    assert second["details"] == {"nature": "fleet_posture", "scope": None, "period": "2026-12", "format": "pdf",
                                 "instances": 2}
    # a refused request writes no report entry
    assert post(viewer, "fleet_posture", "pdf", scope="env:lab").status_code == 404
    assert post(viewer, "fleet_posture", "xlsx").status_code == 400
    assert post(viewer, "console_activity", "pdf").status_code == 403
    assert len(_generated(filled)) == 2


def test_preview_is_not(auth, filled):
    admin = sign_in_admin(auth)
    before = len(journal.entries(filled))
    for nature in ("fleet_posture", "expiry_forecast", "backup_evidence", "release_currency", "console_activity"):
        assert preview(admin.browser, nature).status_code == 200
    assert admin.browser.get("/api/v1/reports").status_code == 200
    assert len(journal.entries(filled)) == before
