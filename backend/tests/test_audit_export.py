import csv
import hashlib
import io
import json
import sqlite3

import pytest

from tests.support.database import on_postgres
from tests.support.operators import as_operator
from ucm_console import audit_sink, db
from ucm_console.audit import chain

DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
CANONICAL_FIELDS = ("at", "actor", "role", "address", "user_agent", "action", "result",
                    "instance_id", "instance_name", "details")


@pytest.fixture
def admin(app):
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "10.0.0.5"
    client.environ_base["HTTP_USER_AGENT"] = "-cmd|' /C calc'!A0"
    return as_operator(client, "console_admin", operator_id=3)


def test_csv_cells_are_neutralised(app, admin):
    with app.app_context():
        audit_sink.record("instance_added", "ok", instance="=1+2", instance_name="=HYPERLINK(\"http://x\")")
        audit_sink.record("unknown_account", "refused", instance_name="+SUM(A1)", details={"name": "@cmd"})
        audit_sink.record("instance_edited", "ok", instance_name="  -2+3")
        audit_sink.record("instance_edited", "ok", instance_name="\tpad")
    text = admin.get("/api/v1/audit/export.csv").get_data(as_text=True)
    table = list(csv.reader(io.StringIO(text)))
    header, body = table[0], table[1:]
    assert "instance_name" in header and "details" in header
    for row in body:
        for cell in row:
            assert not cell.lstrip(" ").startswith(DANGEROUS), cell
    names = [r[header.index("instance_name")] for r in body]
    assert names[:4] == ["'=HYPERLINK(\"http://x\")", "'+SUM(A1)", "'  -2+3", "'\tpad"]
    assert body[0][header.index("instance_id")] == "'=1+2"
    # the exporting request's own agent string is neutralised too
    assert body[-1][header.index("user_agent")].startswith("'-cmd")


def _recompute(doc):
    prev = doc["genesis"]
    for expected, entry in enumerate(doc["entries"], start=1):
        if entry["rank"] != expected or entry["prev_hash"] != prev:
            return expected
        canonical = json.dumps({k: entry[k] for k in CANONICAL_FIELDS},
                               sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        if hashlib.sha256((prev + "\n" + canonical).encode("utf-8")).hexdigest() != entry["hash"]:
            return expected
        prev = entry["hash"]
    if doc["head"] != {"rank": len(doc["entries"]), "hash": prev}:
        return len(doc["entries"]) + 1
    return None


def test_json_export_reverifies(app, admin):
    with app.app_context():
        audit_sink.record("sign_in", "ok", details={"method": "password", "n": 1, "flag": True, "none": None})
        audit_sink.record("instance_added", "ok", instance=4, instance_name="Zürich 東京",
                          details={"nested": {"b": [1, "x"], "a": "é"}, "ratio": 0.5})
        audit_sink.record("unknown_account", "refused", details={"name": "x\r\ny"})
    resp = admin.get("/api/v1/audit/export.json")
    assert resp.status_code == 200
    assert "attachment" in resp.headers["Content-Disposition"]
    doc = json.loads(resp.get_data(as_text=True))
    assert doc["genesis"] == "0" * 64
    assert len(doc["entries"]) == 4
    # recomputed here from the export alone, with the recipe of docs/SECURITY.md
    assert _recompute(doc) is None
    assert chain.verify_export(doc).valid
    # a decimal number is kept as text, so any language rebuilds the same canonical form
    assert doc["entries"][1]["details"]["ratio"] == "0.5"

    doc["entries"][1]["instance_name"] = "Geneva"
    assert _recompute(doc) == 2
    assert chain.verify_export(doc).first_bad_rank == 2


def test_export_holds_no_lock_while_it_streams(app, admin, monkeypatch):
    if on_postgres():
        pytest.skip("SQLite only: PostgreSQL readers never block a writer")
    monkeypatch.setattr(chain, "PAGE", 2)
    with app.app_context():
        for i in range(5):
            audit_sink.record("instance_edited", "ok", details={"i": i})
    resp = admin.get("/api/v1/audit/export.json", buffered=False)
    chunks = iter(resp.response)
    received = [next(chunks), next(chunks)]
    # a writer with a short wait: a reader holding the base would make it fail with "database is locked"
    path = db.engine_of(app).url.database
    other = sqlite3.connect(path, timeout=1, isolation_level=None)
    try:
        other.execute("BEGIN IMMEDIATE")
        other.execute("INSERT INTO settings (key, value, updated_at) VALUES ('probe.export', '1', 'now')")
        other.execute("COMMIT")
    finally:
        other.close()
    received.extend(chunks)
    resp.close()
    doc = json.loads("".join(c.decode() if isinstance(c, bytes) else c for c in received))
    assert len(doc["entries"]) == 6
    assert chain.verify_export(doc).valid


def test_csv_export_carries_the_filter(app, admin):
    with app.app_context():
        audit_sink.record("instance_added", "ok", instance="1", instance_name="kept")
        audit_sink.record("instance_added", "refused", instance="2", instance_name="other result")
        audit_sink.record("instance_edited", "ok", instance="3", instance_name="other action")
    resp = admin.get("/api/v1/audit/export.csv?action=instance_added&result=ok")
    assert resp.status_code == 200
    body = list(csv.DictReader(io.StringIO(resp.get_data(as_text=True))))
    assert [(r["action"], r["result"], r["instance_name"]) for r in body] == [("instance_added", "ok", "kept")]
    with app.app_context(), db.engine().connect() as conn:
        last = chain.from_row(conn.execute(chain.audit_log.select().order_by(chain.audit_log.c.rank.desc())).first())
    assert last["action"] == "audit_exported"
    assert last["details"] == {"format": "csv", "filter": {"action": "instance_added", "result": "ok"}}

    assert admin.get("/api/v1/audit/export.csv?result=maybe").status_code == 400
    # the JSON export stays the whole chain: only the whole chain verifies on its own
    doc = admin.get("/api/v1/audit/export.json?action=instance_added").get_json()
    assert _recompute(doc) is None
    assert {e["action"] for e in doc["entries"]} >= {"instance_added", "instance_edited", "audit_exported"}
