"""Every report opens with its scope, period, count, author, date and version."""
import json
import pathlib

import pytest

from tests.support.inventory import sign_in_admin
from tests.support.posture import scoped_viewer
from tests.support.reports import NATURES, header, preview, real_month, seed
import ucm_console


@pytest.fixture
def filled(auth, fleet):
    seed(fleet)
    return fleet


@pytest.mark.parametrize("nature", [n for n in NATURES if n != "console_activity"])
def test_header_names_scope_period_author(auth, filled, nature):
    viewer = scoped_viewer(auth, "vic", ["env:production", "client:acme"])
    head = header(preview(viewer, nature, "?period=2026-11").get_json()["data"])
    # the labels the scope covers, never the whole fleet for someone limited to part of it
    assert head["Scope"] == "Labels client:acme, env:production"
    assert "Whole fleet" not in head.values()
    assert head["Period"] == "2026-11-01 to 2026-11-30"
    assert head["Instances"] == 3
    assert head["Produced by"] == "vic"
    assert head["Produced on"] == "2027-01-15 08:00 UTC"
    assert head["Console version"] == ucm_console.__version__
    narrowed = header(preview(viewer, nature, "?scope=client:acme").get_json()["data"])
    assert narrowed["Scope"] == "Label client:acme" and narrowed["Instances"] == 2
    admin = sign_in_admin(auth)
    assert header(preview(admin.browser, nature).get_json()["data"])["Scope"] == "Whole fleet"


def test_backup_evidence_states_the_objective(auth, filled):
    admin = sign_in_admin(auth)
    body = preview(admin.browser, "backup_evidence").get_json()["data"]
    assert header(body)["Backup objective applied"] == "168 h by default; 24 h for env:production"
    # only the objectives of labels the scope carries
    viewer = scoped_viewer(auth, "vic", ["env:lab"])
    assert header(preview(viewer, "backup_evidence").get_json()["data"])["Backup objective applied"] == \
        "168 h by default"


def test_console_activity_states_the_chain_check(auth, filled):
    period = real_month(auth)
    admin = sign_in_admin(auth)
    head = header(preview(admin.browser, "console_activity", f"?period={period}").get_json()["data"])
    assert head["Audit chain check"] == "Verified, no fault found"
    assert head["Entries verified"] >= 2
    # the verified rank is the log's own count
    from tests.support import audit as journal
    assert head["Entries verified"] == journal.verify(auth.app).count
    # a broken chain is said so, with the entry at fault
    journal.execute(auth.app, "UPDATE audit_log SET actor = 'mallory' WHERE rank = 1")
    broken = header(preview(admin.browser, "console_activity", f"?period={period}").get_json()["data"])
    assert broken["Audit chain check"].startswith("Not verified: fault at entry 1 ")


def test_console_version_has_one_source(auth, filled, monkeypatch):
    package = json.loads((pathlib.Path(__file__).resolve().parents[2] / "frontend" / "package.json").read_text())
    # the interface's rail prints the version of package.json: the reports print the same
    assert ucm_console.__version__ == package["version"]
    monkeypatch.setattr(ucm_console, "__version__", "9.9.9-test")
    admin = sign_in_admin(auth)
    assert header(preview(admin.browser, "fleet_posture").get_json()["data"])["Console version"] == "9.9.9-test"
