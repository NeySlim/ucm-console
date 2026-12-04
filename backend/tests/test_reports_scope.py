"""A report is never wider than the scope of whoever asks."""
import pytest

from tests.support import audit as journal
from tests.support.inventory import sign_in_admin
from tests.support.posture import DAY, NOW, data, iso, put_state, scoped_viewer
from tests.support.scope_probe import assert_no_leak
from tests.support.reports import NATURES, header, pdf_text, post, preview, real_month, seed

HIDDEN = ("charlie-lab", "https://charlie.example.test", "delta-staging", "https://delta.example.test",
          "echo-bare", "https://echo.example.test")
# an authority of charlie-lab, out of the scope, ends before any of the scope
CLOSER = iso(NOW + 20 * DAY)[:10]


@pytest.fixture
def filled(auth, fleet):
    seed(fleet)
    put_state(fleet, 3, answer=data(**{"cas.next_expiry": iso(NOW + 20 * DAY)}))
    return fleet


def _who(auth, nature):
    """Who asks: a viewer limited to one label, and for the log's report an administrator choosing that label."""
    if nature == "console_activity":
        period = real_month(auth)
        journal.write(auth.app, 2, instance={"id": 3, "name": "charlie-lab"})
        journal.write(auth.app, 1, instance={"id": 1, "name": "alpha-prod"})
        return sign_in_admin(auth).browser, {"scope": "env:production", "period": period}
    return scoped_viewer(auth, "vic", ["env:production"]), {}


@pytest.mark.parametrize("nature", NATURES)
def test_report_never_exceeds_the_requester_scope(auth, filled, nature):
    browser, extra = _who(auth, nature)
    csv = post(browser, nature, "csv", **extra)
    assert csv.status_code == 200, csv.get_json()
    text = pdf_text(post(browser, nature, "pdf", **extra).data)
    shown = csv.data.decode("utf-8")
    for hidden in (*HIDDEN, CLOSER):
        assert hidden not in shown and hidden not in text, hidden
    # the head counts the two instances of the scope, not the five of the fleet
    head = header(preview(browser, nature, "?" + "&".join(f"{k}={v}" for k, v in extra.items())).get_json()["data"])
    assert head["Instances"] == 2
    assert "Instances,2" in shown.replace("\r", "")
    if nature != "console_activity":
        assert "alpha-prod" in shown and "alpha-prod" in text
    if nature == "fleet_posture":
        assert head["Nearest authority expiry"] == f"{iso(NOW + 400 * DAY)[:10]} on alpha-prod"


def test_label_outside_scope_is_refused(auth, filled):
    browser = scoped_viewer(auth, "vic", ["env:production"])
    for label in ("env:lab", "client:acme", "env:nobody-has-it"):
        for resp in (preview(browser, "fleet_posture", f"?scope={label}"), post(browser, "fleet_posture", "csv", scope=label)):
            assert (resp.status_code, resp.get_json()["error"]["code"]) == (404, "unknown_scope"), label
    assert preview(browser, "fleet_posture", "?scope=env:production").status_code == 200
    # nothing was audited as a produced report
    assert not [e for e in journal.entries(filled) if e["action"] == "report_generated"]


def test_console_activity_is_admin_only(auth, filled):
    for role in ("fleet_viewer", "fleet_operator"):
        browser = scoped_viewer(auth, f"u-{role}", ["env:production"], role=role)
        assert preview(browser, "console_activity").status_code == 403
        assert post(browser, "console_activity", "csv").status_code == 403
        listed = [r["nature"] for r in browser.get("/api/v1/reports").get_json()["data"]["reports"]]
        assert listed == [n for n in NATURES if n != "console_activity"]
    admin = sign_in_admin(auth)
    assert preview(admin.browser, "console_activity").status_code == 200
    assert [r["nature"] for r in admin.browser.get("/api/v1/reports").get_json()["data"]["reports"]] == list(NATURES)


@pytest.mark.parametrize("role", ["fleet_viewer", "fleet_operator"])
@pytest.mark.parametrize("nature", [n for n in NATURES if n != "console_activity"])
def test_preview_leaks_nothing(filled, nature, role):
    assert_no_leak(filled.test_client(), f"/api/v1/reports/{nature}/preview", role=role)
    assert_no_leak(filled.test_client(), f"/api/v1/reports/{nature}/preview?period=2026-12", role=role)


def test_label_of_the_scope_nobody_carries_gives_an_empty_report(auth, filled):
    browser = scoped_viewer(auth, "vic", ["env:production", "env:retired"])
    resp = preview(browser, "fleet_posture", "?scope=env:retired")
    assert resp.status_code == 200
    assert header(resp.get_json()["data"])["Instances"] == 0
