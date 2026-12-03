"""The PDF holds the report as text, and nothing an instance names is ever read as markup."""
import http.server
import threading

import pytest
from sqlalchemy import text

from tests.support.inventory import sign_in_admin
from tests.support.reports import pdf_text, post, seed
from ucm_console import db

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
