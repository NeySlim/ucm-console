"""Exports of the whole journal: CSV for reading, JSON for verifying the chain away from the console."""
import csv
import datetime
import io
import json

from flask import Response

from . import chain

COLUMNS = (
    "rank", "at", "actor", "role", "address", "user_agent", "action", "result",
    "instance_id", "instance_name", "details", "prev_hash", "hash",
)
FORMAT = "ucm-console-audit/1"
# a spreadsheet runs a cell that starts with one of these as a formula
_FORMULA = ("=", "+", "-", "@")
_CONTROL = ("\t", "\r", "\n")


def neutralise(cell):
    if cell is None:
        return ""
    if not isinstance(cell, str):
        return cell
    if cell.startswith(_CONTROL) or cell.lstrip(" \t\r\n").startswith(_FORMULA):
        return "'" + cell
    return cell


def _rows(engine):
    # the head is read first: every entry up to it is committed, later ones wait for the next export
    with engine.connect() as conn:
        head = chain.read_head(conn)
        yield head
        yield from chain.iter_entries(conn, head["rank"])


def _csv(engine):
    entries = _rows(engine)
    next(entries)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(COLUMNS)
    for entry in entries:
        values = dict(entry)
        if values["details"] is not None:
            values["details"] = chain.dumps(values["details"])
        writer.writerow([neutralise(values[c]) for c in COLUMNS])
        if buf.tell() > 64 * 1024:
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate()
    yield buf.getvalue()


def _json(engine):
    entries = _rows(engine)
    head = next(entries)
    yield ('{"format":' + json.dumps(FORMAT) + ',"genesis":' + json.dumps(chain.GENESIS)
           + ',"head":' + json.dumps(head) + ',"entries":[')
    first = True
    for entry in entries:
        yield ("" if first else ",") + json.dumps({c: entry[c] for c in COLUMNS}, ensure_ascii=False)
        first = False
    yield "]}"


def _name(ext):
    return f"audit-{datetime.datetime.now(datetime.UTC):%Y%m%d-%H%M%S}.{ext}"


def response(engine, fmt):
    body, mimetype = (_csv(engine), "text/csv") if fmt == "csv" else (_json(engine), "application/json")
    resp = Response(body, mimetype=mimetype)
    resp.headers["Content-Disposition"] = f'attachment; filename="{_name(fmt)}"'
    return resp
