"""A report as CSV: its head as field and value, then each table under its title; UTF-8, cells neutralised."""
import csv as _csv
import io

from ..audit.export import neutralise
from ..safe_text import clean

CELL_LIMIT = 512


def _cell(value):
    if isinstance(value, str):
        value = clean(value, CELL_LIMIT)
    return neutralise(value)


def render(report):
    buf = io.StringIO(newline="")
    writer = _csv.writer(buf)
    writer.writerow([_cell(report.title)])
    for label, value in report.header:
        writer.writerow([_cell(label), _cell(value)])
    for section in report.sections:
        writer.writerow([])
        writer.writerow([_cell(section.title)])
        writer.writerow([_cell(c) for c in section.columns])
        for row in section.rows:
            writer.writerow([_cell(v) for v in row])
    return buf.getvalue().encode("utf-8")
