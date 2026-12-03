import csv
import io

import pytest

from tests.support.audit import rows, write
from tests.support.operators import anonymous, as_operator
from ucm_console import audit_sink
from ucm_console.audit import chain

READS = ("/api/v1/audit", "/api/v1/audit/1", "/api/v1/audit/export.csv", "/api/v1/audit/export.json")


@pytest.fixture
def admin(app):
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "10.0.0.5"
    return as_operator(client, "console_admin", operator_id=7)


def test_no_route_edits_or_deletes(app, admin):
    audit_rules = [r for r in app.url_map.iter_rules() if r.rule.startswith("/api/v1/audit")]
    assert len(audit_rules) >= 5
    for rule in audit_rules:
        methods = set(rule.methods) - {"HEAD", "OPTIONS"}
        allowed = {"GET", "POST"} if rule.rule == "/api/v1/audit/verify" else {"GET"}
        assert methods <= allowed, (rule.rule, methods)
    assert {r.rule for r in audit_rules if "POST" in r.methods} == {"/api/v1/audit/verify"}

    write(app, 2)
    before = rows(app)
    for method in ("put", "patch", "delete", "post"):
        for path in ("/api/v1/audit", "/api/v1/audit/1"):
            assert getattr(admin, method)(path, json={"actor": "x"}).status_code == 405, (method, path)
    assert rows(app) == before


def _times(monkeypatch, stamps):
    it = iter(stamps)
    monkeypatch.setattr(chain, "now", lambda: next(it))


def test_filters(app, admin, monkeypatch):
    _times(monkeypatch, [
        "2026-01-01T10:00:00.000Z", "2026-02-01T10:00:00.000Z", "2026-03-01T10:00:00.000Z",
        "2026-04-01T10:00:00.000Z", "2026-05-01T10:00:00.000Z",
    ])
    with app.app_context():
        audit_sink.record("sign_in", "ok", details={"method": "password"})
        audit_sink.record("sign_in_failed", "failed", details={"reason": "bad code"})
        audit_sink.record("instance_added", "ok", instance=11, instance_name="paris-prod", details={"key_prefix": "ucm_ab"})
        audit_sink.record("unknown_account", "refused", details={"name": "mallory"})
        audit_sink.record("instance_removed", "ok", instance=12, instance_name="lyon-test")
    monkeypatch.setattr(chain, "now", lambda: "2026-06-01T10:00:00.000Z")

    def ranks(**params):
        resp = admin.get("/api/v1/audit", query_string=params)
        assert resp.status_code == 200, resp.get_json()
        return [e["rank"] for e in resp.get_json()["data"]["entries"]]

    assert ranks() == [5, 4, 3, 2, 1]
    assert ranks(action="sign_in") == [1]
    assert ranks(result="refused") == [4]
    assert ranks(result="ok") == [5, 3, 1]
    assert ranks(instance="11") == [3]
    assert ranks(q="PARIS") == [3]
    assert ranks(q="mallory") == [4]
    assert ranks(q="100%") == []
    assert ranks(**{"from": "2026-02-15", "to": "2026-04-15"}) == [4, 3]
    assert ranks(**{"from": "2026-04-01T10:00:00Z"}) == [5, 4]
    assert ranks(operator="system") == [5, 4, 3, 2, 1]
    assert ranks(operator="7") == []

    page = admin.get("/api/v1/audit", query_string={"per_page": 2, "page": 2}).get_json()["data"]
    assert [e["rank"] for e in page["entries"]] == [3, 2]
    assert page["total"] == 5 and page["page"] == 2 and page["per_page"] == 2

    entry = admin.get("/api/v1/audit/3").get_json()["data"]
    assert entry["action"] == "instance_added"
    assert entry["instance_id"] == "11" and entry["instance_name"] == "paris-prod"
    assert entry["details"] == {"key_prefix": "ucm_ab"}
    assert len(entry["hash"]) == 64 and entry["prev_hash"] == admin.get("/api/v1/audit/2").get_json()["data"]["hash"]
    assert admin.get("/api/v1/audit/99").status_code == 404

    for bad in ({"result": "maybe"}, {"from": "yesterday"}, {"page": "0"}, {"per_page": "1000"}):
        resp = admin.get("/api/v1/audit", query_string=bad)
        assert resp.status_code == 400, bad
        assert resp.get_json()["error"]["code"] == "invalid_filter"


def test_only_console_admin_reads(app):
    write(app, 1)
    client = app.test_client()
    anonymous(client)
    for path in READS:
        assert client.get(path).status_code == 401, path
    assert client.post("/api/v1/audit/verify").status_code == 401
    for role in ("fleet_viewer", "fleet_operator"):
        as_operator(client, role)
        for path in READS:
            assert client.get(path).status_code == 403, (role, path)
        assert client.post("/api/v1/audit/verify").status_code == 403
    as_operator(client, "console_admin")
    for path in READS:
        assert client.get(path).status_code == 200, path
    assert client.post("/api/v1/audit/verify").status_code == 200


def test_export_is_audited(app, admin):
    write(app, 2)
    resp = admin.get("/api/v1/audit/export.csv")
    assert resp.status_code == 200
    assert resp.mimetype == "text/csv"
    assert "attachment" in resp.headers["Content-Disposition"]
    exported = list(csv.DictReader(io.StringIO(resp.get_data(as_text=True))))
    # the export carries its own entry, written before the rows were read
    assert exported[-1]["action"] == "audit_exported"
    assert exported[-1]["actor"] == "7"

    resp = admin.get("/api/v1/audit/export.json")
    assert resp.status_code == 200
    doc = resp.get_json()
    assert doc["entries"][-1]["action"] == "audit_exported"
    assert doc["entries"][-1]["details"] == {"format": "json"}

    verdict = admin.post("/api/v1/audit/verify").get_json()["data"]
    assert verdict["valid"] is True and verdict["first_bad_rank"] is None

    stored = rows(app)
    done = [(r["action"], r["actor"], r["role"], r["address"]) for r in stored[2:]]
    assert done == [
        ("audit_exported", "7", "console_admin", "10.0.0.5"),
        ("audit_exported", "7", "console_admin", "10.0.0.5"),
        ("audit_verified", "7", "console_admin", "10.0.0.5"),
    ]
    assert stored[2]["details"] == '{"format":"csv"}'
