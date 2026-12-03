"""The inventory as CSV: the caller's scope only, no cell a spreadsheet would run, no secret column."""
import csv
import io

from tests.support import audit as journal
from tests.support.fleet import create_fleet
from tests.support.scope_probe import assert_no_leak
from ucm_console.inventory.export import COLUMNS

pytest_plugins = ("tests.support.loopback", "tests.support.inventory")

DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def _rows(resp):
    assert resp.status_code == 200 and resp.mimetype == "text/csv"
    return list(csv.reader(io.StringIO(resp.get_data(as_text=True))))


def test_csv_cells_are_neutralised(admin, fake_instance):
    # what the instance reports is not trusted either
    fake_instance.respond(set={"version": "\t=3.5", "instance_id": "@f00"})
    admin.added(fake_instance, name="=HYPERLINK(\"https://evil.example\")", labels=["env:lab"])
    create_fleet(admin.env.app, ((50, "+cmd|' /C calc'!A0", "https://plus.example.test", ("-x",)),
                                 (51, "@SUM(1)", "https://at.example.test", ())))
    rows = _rows(admin.browser.get("/api/v1/instances/export.csv"))
    assert tuple(rows[0]) == COLUMNS
    assert not {"api_key", "api_key_sealed", "ca_pem", "pin"} & set(rows[0])
    assert len(rows) == 4
    cells = [c for row in rows for c in row]
    assert not [c for c in cells if c.startswith(DANGEROUS)]
    assert "'=HYPERLINK(\"https://evil.example\")" in cells and "'\t=3.5" in cells and "'@f00" in cells
    assert fake_instance.api_key not in "".join(cells)
    assert journal.entries(admin.env.app)[-1]["action"] == "inventory_exported"


def test_export_is_scoped(auth, fleet):
    client = fleet.test_client()
    assert_no_leak(client, "/api/v1/instances/export.csv", label="env:production")
    assert_no_leak(client, "/api/v1/instances/export.csv", label="client:acme", role="fleet_operator")
    oid, secret = auth.operator("vic", role="fleet_viewer")
    admin = auth.operator("dana")
    b = auth.browser()
    auth.sign_in(b, "dana", admin[1])
    b.put(f"/api/v1/operators/{oid}/scope", json={"kind": "labels", "values": ["client:acme"]},
          headers={"X-Fresh-Code": auth.fresh(admin[1])})
    viewer = auth.browser("10.0.0.9")
    auth.sign_in(viewer, "vic", secret)
    rows = _rows(viewer.get("/api/v1/instances/export.csv"))
    assert [r[0] for r in rows[1:]] == ["2", "4"]
    rows = _rows(viewer.get("/api/v1/instances/export.csv", query_string={"scope": "env:staging"}))
    assert [r[0] for r in rows[1:]] == ["4"]
    # a label outside the scope narrows to nothing, never to its holders
    assert _rows(viewer.get("/api/v1/instances/export.csv", query_string={"scope": "env:lab"}))[1:] == []
    assert len(_rows(b.get("/api/v1/instances/export.csv"))) == 6
