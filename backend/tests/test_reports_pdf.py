"""The PDF holds the report as text, and nothing an instance names is ever read as markup."""
import http.server
import re
import threading
import time

import pytest
from sqlalchemy import text

from tests.support.inventory import sign_in_admin
from tests.support.reports import DECEMBER, day_row, pdf_text, post, seed
from ucm_console import db
from ucm_console.reports import pdf
from ucm_console.reports.model import Report, Section

IMG = "<img src=http://127.0.0.1:{port}/x.png>"


@pytest.fixture
def witness():
    """A server that counts the requests it gets: a PDF that fetched something would show here."""
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], hits
    server.shutdown()
    server.server_close()


def _rename(app, ident, name):
    with db.engine_of(app).begin() as conn:
        conn.execute(text("UPDATE instances SET name = :n WHERE id = :i"), {"n": name, "i": ident})


@pytest.fixture
def admin(auth, fleet):
    seed(fleet)
    return sign_in_admin(auth).browser


def test_pdf_opens_and_holds_the_expected_text(admin):
    resp = post(admin, "fleet_posture", "pdf", period="2026-12")
    assert resp.status_code == 200 and resp.mimetype == "application/pdf"
    assert 'filename="fleet_posture-2026-12.pdf"' in resp.headers["Content-Disposition"]
    body = pdf_text(resp.data)
    for expected in ("Fleet posture", "Whole fleet", "2026-12-01 to 2026-12-31", "alpha-prod",
                     "https://bravo.example.test", "Posture at the end of the period", "In order", "1 / "):
        assert expected in body, expected
    assert "Console version" in body and "Produced by" in body


def test_markup_in_an_instance_name_is_printed_as_text(admin, fleet, witness):
    port, hits = witness
    image = IMG.format(port=port)
    _rename(fleet, 1, image)
    _rename(fleet, 2, "<b>bold</b><script>x</script>")
    for nature in ("fleet_posture", "backup_evidence", "release_currency", "expiry_forecast"):
        body = pdf_text(post(admin, nature, "pdf").data)
        assert image in body and "<b>bold</b><script>x</script>" in body, nature
    assert hits == []


def test_markdown_in_an_instance_name_is_printed_as_text(admin, fleet):
    _rename(fleet, 1, "**x**")
    _rename(fleet, 2, "__y__")
    _rename(fleet, 3, "--z--")
    body = pdf_text(post(admin, "fleet_posture", "pdf").data)
    for name in ("**x**", "__y__", "--z--"):
        assert name in body, name


def test_long_names_are_bounded(admin, fleet):
    _rename(fleet, 1, "n" * 190)
    body = pdf_text(post(admin, "fleet_posture", "pdf").data)
    assert "n" * 190 not in body and "n" * 100 not in body
    assert "n" * 70 + "..." in body.replace(" ", "")


def _large_fleet_outside(app, count=600):
    """`count` instances, every day of December outside the backup objective."""
    from tests.support.fleet import create_fleet
    from tests.support.reports import verdicts
    create_fleet(app, [(i, f"inst-{i:04d}", f"https://i{i}.example.test", ()) for i in range(100, 100 + count)])
    values = {"polls": 1, "answers": 1, "last_poll_at": 1, "version": "3.5", "on_current_version": 1,
              "backup_in_objective": 0, "backup_age_hours": 400, "objective_hours": 168, **verdicts()}
    names = ["instance_id", "day", *values]
    sql = (f"INSERT INTO daily_aggregates ({', '.join(names)}) VALUES ({', '.join(':' + n for n in names)})")
    with db.engine_of(app).begin() as conn:
        conn.execute(text(sql), [{"instance_id": i, "day": d, **values}
                                 for i in range(100, 100 + count) for d in DECEMBER])


def test_backup_evidence_pdf_groups_days_into_ranges(admin, fleet):
    _large_fleet_outside(fleet)
    started = time.monotonic()
    resp = post(admin, "backup_evidence", "pdf", period="2026-12")
    elapsed = time.monotonic() - started
    assert resp.status_code == 200
    body = pdf_text(resp.data)
    # one line per instance and run of days of the same status, not one per day
    assert "inst-0100 2026-12-01 2026-12-31 31 400 168 Outside objective" in body
    assert "inst-0699 2026-12-01 2026-12-31 31" in body
    assert "lines printed" not in body
    assert elapsed < 10 and len(resp.data) < 600_000, (elapsed, len(resp.data))
    # the CSV keeps every day
    assert post(admin, "backup_evidence", "csv", period="2026-12").data.decode().count("inst-0100,2026-12-") == 31


def test_backup_evidence_pdf_breaks_a_range_on_a_change_of_status(admin, fleet):
    _rows = [("2026-12-01", 0), ("2026-12-02", 0), ("2026-12-03", 1), ("2026-12-04", None), ("2026-12-05", 0)]
    with db.engine_of(fleet).begin() as conn:
        conn.execute(text("DELETE FROM daily_aggregates WHERE instance_id = 1"))
    for day, flag in _rows:
        day_row(fleet, 1, day, in_objective=flag)
    body = pdf_text(post(admin, "backup_evidence", "pdf", period="2026-12").data)
    assert "alpha-prod 2026-12-01 2026-12-02 2 3 168 Outside objective" in body
    assert "alpha-prod 2026-12-04 2026-12-04 1 3 168 Not read" in body
    assert "alpha-prod 2026-12-05 2026-12-05 1 3 168 Outside objective" in body
    assert "alpha-prod 2026-12-06 2026-12-31 26 No measure" in body
    assert "alpha-prod 2026-12-03" not in body


def test_backup_evidence_pdf_keeps_two_runs_around_a_day_within_objective(admin, fleet):
    with db.engine_of(fleet).begin() as conn:
        conn.execute(text("DELETE FROM daily_aggregates WHERE instance_id = 1"))
    for day, flag in zip(DECEMBER[:5], (0, 0, 1, 0, 0)):
        day_row(fleet, 1, day, in_objective=flag)
    body = pdf_text(post(admin, "backup_evidence", "pdf", period="2026-12").data)
    assert "alpha-prod 2026-12-01 2026-12-02 2 3 168 Outside objective" in body
    assert "alpha-prod 2026-12-04 2026-12-05 2 3 168 Outside objective" in body
    assert "alpha-prod 2026-12-03" not in body


def test_pdf_table_rows_are_capped_and_the_rest_named():
    rows = [[f"row-{i:05d}"] for i in range(pdf.PDF_ROW_LIMIT + 7)]
    data = pdf.render(Report("backup_evidence", "Report", "", [("a", "b")],
                             [Section("days", "Days", ["Name"], rows)], "en"))
    body = pdf_text(data)
    assert f"row-{pdf.PDF_ROW_LIMIT - 1:05d}" in body and f"row-{pdf.PDF_ROW_LIMIT:05d}" not in body
    assert f"{pdf.PDF_ROW_LIMIT} of {pdf.PDF_ROW_LIMIT + 7} lines printed. The 7 others are in the CSV, " \
           "which holds every line." in body
    fr = pdf_text(pdf.render(Report("backup_evidence", "Rapport", "", [("a", "b")],
                                    [Section("days", "Jours", ["Nom"], rows)], "fr")))
    assert f"{pdf.PDF_ROW_LIMIT} lignes imprimées sur {pdf.PDF_ROW_LIMIT + 7}. Les 7 autres sont dans le CSV, " \
           "qui contient toutes les lignes." in fr
    # the line comes before the table
    assert body.index("lines printed") < body.index("row-00000")


def test_page_count_alias_is_not_read_in_the_data():
    body = pdf_text(pdf.render(Report("fleet_posture", "{nb} report", "{nb}-pages", [("{nb}", "{nb}-pages")], [],
                                      "en")))
    assert "{nb} report {nb}-pages {nb} {nb}-pages" in body
    assert body.endswith("{nb} report - 1 / 1")
    # the alias itself, met in the data, is written as its code point and never replaced by the count
    alias = pdf_text(pdf.render(Report("fleet_posture", "T", "\ue000", [("x", "\ue000-pages")], [], "en")))
    assert "\\ue000-pages" in alias and "1-pages" not in alias


def test_the_bound_never_splits_an_escape():
    whole = ["a"] * 90
    for n in range(70, 80):
        value = "a" * n + "\x01\u2028" + "z" * 10
        parts = ["a"] * n + ["\\x01", "\\u2028"] + ["z"] * 10
        out = pdf._text(value)
        assert out.endswith("...")
        # what is kept is a run of whole escapes, never a piece of one
        assert any(out[:-3] == "".join(parts[:k]) for k in range(len(parts) + 1)), out
    assert pdf._text("".join(whole)).endswith("...")


def test_page_count_sits_where_its_text_ends():
    """The footer is right aligned on about the width of "page / total" (an alias of 20 characters moved it 86 pt)."""
    import io
    from pypdf import PdfReader
    seen = []

    def visit(text, cm, tm, font_dict, font_size):
        if "  -  " in text:
            seen.append(tm[4] + cm[4])

    data = pdf.render(Report("fleet_posture", "Title", "", [("a", "b")], [], "en"))
    PdfReader(io.BytesIO(data)).pages[0].extract_text(visitor_text=visit)
    doc = pdf._Document("Title")
    doc.set_font("report", "", 8)
    start = (297 - 12 - doc.get_string_width("Title  -  1 / 1")) * 72 / 25.4
    assert len(seen) == 1 and abs(seen[0] - start) < 6, (seen, start)


def test_characters_no_font_draws_are_written_as_code_points(admin, fleet):
    korean, emoji = "한국어", "\U00010400"
    assert not set(map(ord, korean + emoji)) & pdf._covered()
    _rename(fleet, 1, korean + emoji + "-prod")
    body = pdf_text(post(admin, "fleet_posture", "pdf").data)
    assert "\\ud55c\\uad6d\\uc5b4\\U00010400-prod" in body
    assert "Characters the embedded fonts cannot draw are written as \\uXXXX; the CSV holds the exact text." in body
    fr = pdf_text(post(admin, "fleet_posture", "pdf", lang="fr").data)
    assert "écrits \\uXXXX ; le CSV contient le texte exact." in fr
    csv = post(admin, "fleet_posture", "csv").data.decode()
    assert korean + emoji + "-prod" in csv


def test_escapes_are_never_cut_by_the_bound(admin, fleet):
    _rename(fleet, 1, "한" * 90)
    body = pdf_text(post(admin, "fleet_posture", "pdf").data).replace(" ", "")
    assert "\\ud55c" * 12 + "..." in body
    assert "\\ud55c" * 13 not in body
    assert not re.search(r"\\u(?![0-9a-f]{4})", body.replace("\\uXXXX", ""))


def test_no_legend_when_every_character_is_drawn(admin):
    assert "cannot draw" not in pdf_text(post(admin, "fleet_posture", "pdf").data)
