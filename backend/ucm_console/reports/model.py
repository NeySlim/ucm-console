"""What a data module hands to the renderers: a header and tables of already translated text."""
from dataclasses import dataclass, field


@dataclass
class Section:
    key: str
    title: str
    columns: list
    rows: list
    note: str | None = None
    # the PDF may print fewer rows than the CSV (a note then says so)
    pdf_rows: list | None = None
    pdf_columns: list | None = None


@dataclass
class Report:
    nature: str
    title: str
    description: str
    header: list  # (label, value)
    sections: list = field(default_factory=list)
    lang: str = "en"
