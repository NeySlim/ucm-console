"""A report as PDF: text and tables drawn with the embedded fonts.

No HTML, no markdown, no link and no image is ever given to the library, no font is read outside the package's
folder, and every string a data module holds is printed as text, bounded."""
import functools
import logging
import warnings
from pathlib import Path

from fontTools.ttLib import TTFont
from fpdf import FPDF

from ..safe_text import clean, tokens
from . import texts

FONT_DIR = Path(__file__).resolve().parent / "fonts"
# the only font files a report loads: name -> (family, style)
FONTS = {
    "DejaVuSans.ttf": ("report", ""),
    "DejaVuSans-Bold.ttf": ("report", "B"),
    "UCMReportCJK-Regular.ttf": ("cjk", ""),
}
CELL_LIMIT = 80
HEADER_LIMIT = 240
# a note is the console's own text, never an instance's
NOTE_LIMIT = 800
# a table prints at most this many rows; a line above it counts the rest, which the CSV holds
PDF_ROW_LIMIT = 2000
log = logging.getLogger(__name__)
# the page alias is narrower than any count on purpose; set once, as catch_warnings is not thread-safe
warnings.filterwarnings("ignore", message="The total page count", category=UserWarning)


class FontError(ValueError):
    pass


def font_file(name):
    """The path of a font of the package; any other name, or a path, is refused."""
    if name not in FONTS:
        raise FontError("not a font of the package")
    path = (FONT_DIR / name).resolve()
    if path.parent != FONT_DIR or not path.is_file():
        raise FontError("not a font of the package")
    return path


class _Document(FPDF):
    def __init__(self, title):
        super().__init__(orientation="L", format="A4")
        self.report_title = title
        self.replaced = False
        for name, (family, style) in FONTS.items():
            self.add_font(family, style, str(font_file(name)))
        # the CJK font has one weight: bold text falls back on it too
        self.add_font("cjk", "B", str(font_file("UCMReportCJK-Regular.ttf")))
        self.set_fallback_fonts(["cjk"])
        self.set_margins(12, 12, 12)
        self.set_auto_page_break(True, margin=14)
        # a one-character alias in the private use area: _text rewrites that character, so no data holds it, and
        # a short one keeps the footer aligned (the cell is sized on the alias, not on the count)
        self.nb_alias = "\ue000"
        self.alias_nb_pages(self.nb_alias)

    def footer(self):
        self.set_y(-10)
        self.set_font("report", "", 8)
        self.set_text_color(110)
        self.cell(0, 5, f"{_text(self.report_title, doc=self)}  -  {self.page_no()} / {self.nb_alias}", align="R")
        self.set_text_color(0)


@functools.cache
def _covered():
    """The code points every style prints: each DejaVu style or, failing it, the CJK fallback."""
    cmaps = {name: set(TTFont(font_file(name), lazy=True).getBestCmap()) for name in FONTS}
    cjk = cmaps["UCMReportCJK-Regular.ttf"]
    return frozenset((cmaps["DejaVuSans.ttf"] | cjk) & (cmaps["DejaVuSans-Bold.ttf"] | cjk))


def _named(ch):
    code = ord(ch)
    if code < 0x20 or code in _covered():
        return ch
    return f"\\u{code:04x}" if code <= 0xFFFF else f"\\U{code:08x}"


def _text(value, limit=CELL_LIMIT, doc=None):
    """Bounded text. A character no embedded font has is written as its code point before the bound, which then
    never cuts an escape; `doc.replaced` records that one was written."""
    if value is None:
        return ""
    escaped = tokens(value, limit * 4)
    named = [_named(tok) if len(tok) == 1 else tok for tok in escaped]
    if doc is not None and any(new != old for new, old in zip(named, escaped)):
        doc.replaced = True
    if sum(map(len, named)) <= limit:
        return "".join(named)
    kept, size = [], 0
    for tok in named:
        if size + len(tok) > limit - 3:
            break
        kept.append(tok)
        size += len(tok)
    return "".join(kept) + "..."


def _widths(pdf, columns, rows, total, limit):
    """Column widths from the drawn text: each column as wide as its widest cell when the table fits; otherwise
    the columns whose cells hold several words give way first, down to their longest word."""
    pad = 2 * pdf.c_margin + 0.5
    floor, ceiling = 10.0, total * 0.3

    def drawn(texts, style):
        pdf.set_font("report", style, 8)
        return max((pdf.get_string_width(t) for t in texts), default=0.0)

    need, least = [], []
    for i, name in enumerate(columns):
        cells = [_text(r[i], limit) for r in rows[:200]]
        heading = drawn(_text(name).split(), "B")
        whole = min(max(heading, drawn(cells, ""), floor), ceiling)
        word = min(max(heading, drawn([w for c in cells for w in c.split()], ""), floor), whole)
        need.append(whole + pad)
        least.append(word + pad)
    pdf.set_font("report", "", 8)
    over, give = sum(need) - total, sum(need) - sum(least)
    if over > 0 and give > 0:
        cut = min(1.0, over / give)
        need = [n - (n - w) * cut for n, w in zip(need, least)]
    scale = total / sum(need)
    return [w * scale for w in need]


def _table(pdf, columns, rows, headings=True, limit=CELL_LIMIT):
    width = pdf.w - pdf.l_margin - pdf.r_margin
    pdf.set_font("report", "", 8)
    with pdf.table(col_widths=_widths(pdf, columns, rows, width, limit), text_align="LEFT", line_height=4.5,
                   first_row_as_headings=headings, borders_layout="HORIZONTAL_LINES") as table:
        if headings:
            head = table.row()
            for name in columns:
                head.cell(_text(name, doc=pdf))
        for values in rows:
            row = table.row()
            for value in values:
                row.cell(_text(value, limit, pdf))


def render(report):
    t = texts.translator(report.lang if report.lang in texts.LANGUAGES else texts.FALLBACK)
    pdf = _Document(report.title)
    pdf.set_title(clean(report.title, 200))
    pdf.set_creator("UCM Console")
    pdf.add_page()
    pdf.set_font("report", "B", 16)
    pdf.cell(0, 9, _text(report.title, 200, pdf), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("report", "", 9)
    pdf.multi_cell(0, 4.5, _text(report.description, 400, pdf), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    _table(pdf, ["", ""], [[label, value] for label, value in report.header], headings=False, limit=HEADER_LIMIT)
    for section in report.sections:
        pdf.ln(5)
        pdf.set_font("report", "B", 11)
        pdf.cell(0, 6, _text(section.title, 200, pdf), new_x="LMARGIN", new_y="NEXT")
        rows = section.rows if section.pdf_rows is None else section.pdf_rows
        columns = section.columns if section.pdf_columns is None else section.pdf_columns
        if section.note:
            pdf.set_font("report", "", 8)
            pdf.multi_cell(0, 4, _text(section.note, NOTE_LIMIT, pdf), new_x="LMARGIN", new_y="NEXT")
        if len(rows) > PDF_ROW_LIMIT:
            pdf.set_font("report", "", 8)
            pdf.multi_cell(0, 4, t("note.pdf_rows_left", shown=PDF_ROW_LIMIT, total=len(rows),
                                   missing=len(rows) - PDF_ROW_LIMIT), new_x="LMARGIN", new_y="NEXT")
        if rows:
            _table(pdf, columns, rows[:PDF_ROW_LIMIT])
    if pdf.replaced:
        pdf.ln(4)
        pdf.set_font("report", "", 8)
        pdf.multi_cell(0, 4, t("note.replaced_characters"), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
