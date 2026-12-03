"""The CSV of a report: UTF-8, and no cell a spreadsheet would run."""
import csv
import io

import pytest
from sqlalchemy import text

from tests.support.inventory import sign_in_admin
from tests.support.reports import post, seed
from ucm_console import db


@pytest.fixture
def admin(auth, fleet):
    seed(fleet)
    return sign_in_admin(auth).browser


def _rename(app, ident, name):
    with db.engine_of(app).begin() as conn:
        conn.execute(text("UPDATE instances SET name = :n WHERE id = :i"), {"n": name, "i": ident})


def test_cells_are_neutralised(admin, fleet):
    names = ["=HYPERLINK(\"http://example.test\")", "+1+1", "-2+3", "@SUM(A1)", "\tcmd"]
    for ident, name in enumerate(names, start=1):
        _rename(fleet, ident, name)
    for nature in ("fleet_posture", "backup_evidence", "release_currency", "expiry_forecast"):
        resp = post(admin, nature, "csv")
        assert resp.status_code == 200 and resp.mimetype == "text/csv", nature
        cells = [c for row in csv.reader(io.StringIO(resp.data.decode("utf-8"))) for c in row]
        for name in names:
            assert "'" + name in cells and name not in cells, (nature, name)
        # a value that merely contains a sign later on is left alone
        assert not any(c.lstrip(" \t").startswith(("=", "+", "@")) for c in cells), nature


def test_utf8(admin, fleet):
    _rename(fleet, 1, "Pâtisserie 東京 Привет")
    resp = post(admin, "fleet_posture", "csv", lang="fr")
    assert "utf-8" in resp.headers["Content-Type"]
    decoded = resp.data.decode("utf-8")
    assert "Pâtisserie 東京 Привет" in decoded and "Posture du parc" in decoded
    assert 'filename="fleet_posture-2026-12.csv"' in resp.headers["Content-Disposition"]
