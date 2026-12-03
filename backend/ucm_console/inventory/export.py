"""The inventory as CSV: the caller's scope only, cells neutralised as in the audit export, no secret column."""
import csv
import datetime
import io

from flask import Response

from ..audit.export import neutralise
from . import store

COLUMNS = ("id", "name", "url", "labels", "trust_mode", "key_prefix", "key_scopes", "key_networks",
           "key_expires_at", "instance_id", "generation", "version", "ha", "created_at", "updated_at")


def _cell(value):
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    elif isinstance(value, bool):
        value = "yes" if value else "no"
    return neutralise(value)


def response(conn, ids):
    found = store.rows(conn, ids)
    labels = store.labels_of(conn, [r["id"] for r in found])
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(COLUMNS)
    for r in found:
        shown = store.view(r, labels.get(r["id"], []))
        writer.writerow([_cell(shown[c]) for c in COLUMNS])
    resp = Response(buf.getvalue(), mimetype="text/csv")
    name = f"instances-{datetime.datetime.now(datetime.UTC):%Y%m%d-%H%M%S}.csv"
    resp.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return resp, len(found)
