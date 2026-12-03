"""Reports in tests: a fleet with a month of daily rows, the routes played, a PDF read back as text."""
import io
import re
import time

from pypdf import PdfReader

from ucm_console.aggregates.daily import COLUMNS
from ucm_console.posture.rules import DIMENSIONS

from .aggregates import put
from .posture import fleet_states

# the test clock starts on 2027-01-15: the previous calendar month is December 2026
DECEMBER = [f"2026-12-{d:02d}" for d in range(1, 32)]
NOVEMBER = [f"2026-11-{d:02d}" for d in range(1, 31)]
NATURES = ("fleet_posture", "expiry_forecast", "backup_evidence", "release_currency", "console_activity")


def verdicts(**changes):
    return {**{COLUMNS[d]: "ok" for d in DIMENSIONS}, **{COLUMNS[k]: v for k, v in changes.items()}}


def day_row(app, ident, day, current=1, in_objective=1, running="3.5", **verdict):
    put(app, ident, day, version=running, on_current_version=current, backup_in_objective=in_objective,
        backup_age_hours=3, objective_hours=168, **verdicts(**verdict))


def seed(app, days=DECEMBER, ids=(1, 2, 3, 4, 5)):
    """A fleet in order, every day of the days measured, a state for each instance."""
    fleet_states(app)
    for ident in ids:
        for day in days:
            day_row(app, ident, day)


def pdf_text(data):
    """The text of a PDF, its line breaks and runs of spaces folded."""
    assert data.startswith(b"%PDF")
    reader = PdfReader(io.BytesIO(data))
    return re.sub(r"\s+", " ", "\n".join(page.extract_text() for page in reader.pages))


def post(browser, nature, fmt, **body):
    return browser.post(f"/api/v1/reports/{nature}", json={"format": fmt, **body})


def preview(browser, nature, query=""):
    return browser.get(f"/api/v1/reports/{nature}/preview{query}")


def section(body, key):
    return next(s for s in body["sections"] if s["key"] == key)


def header(body):
    return {h["label"]: h["value"] for h in body["header"]}


def real_month(auth):
    """The month of the real clock, for what the audit log stamps itself: the test clock follows it."""
    now = int(time.time())
    auth.clock.t = now - now % 30
    return time.strftime("%Y-%m", time.gmtime(now))
