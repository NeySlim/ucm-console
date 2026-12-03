"""Exports of the journal: CSV of the entries a filter keeps, JSON of the whole chain to verify away from the console."""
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


def _rows(engine, conds=()):
    # the head is read first: every entry up to it is committed, later ones wait for the next export;
    # one short connection per page, so no read transaction stays open while the body is sent
    with engine.connect() as conn:
        head = chain.read_head(conn)
    yield head
    after = 0
    while after < head["rank"]:
        with engine.connect() as conn:
            page = chain.read_page(conn, after, head["rank"], conds)
        if not page:
            return
        yield from page
        after = page[-1]["rank"]


def _csv(engine, conds):
    entries = _rows(engine, conds)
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


def response(engine, fmt, conds=()):
    """`conds` filter the CSV only: the JSON export is the whole chain, the only form that verifies on its own."""
    body, mimetype = (_csv(engine, conds), "text/csv") if fmt == "csv" else (_json(engine), "application/json")
    resp = Response(body, mimetype=mimetype)
    resp.headers["Content-Disposition"] = f'attachment; filename="{_name(fmt)}"'
    return resp
