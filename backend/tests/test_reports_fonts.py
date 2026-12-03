"""The fonts of the PDFs: the files are the ones recorded, every language prints, nothing loads from elsewhere."""
import hashlib
import logging
import pathlib
import re

import pytest
from fontTools.ttLib import TTFont
from fpdf import FPDF

from tests.support.reports import pdf_text
from ucm_console.reports import pdf
from ucm_console.reports.model import Report

SOURCES = pdf.FONT_DIR / "SOURCES.txt"
WITNESS = {
    "en": "The quick brown fox jumps over the lazy dog",
    "fr": "Voix ambiguë d'un cœur qui, au zéphyr, préfère les jattes de kiwis",
    "de": "Zwölf Boxkämpfer jagen Viktor quer über den großen Sylter Deich",
    "es": "El veloz murciélago hindú comía feliz cardillo y kiwi, la cigüeña",
    "it": "Quel fez sghembo copre davanti, perché è già più tardi",
    "ja": "吾輩は猫である。名前はまだ無い。検索エンジン",
    "pt": "A rápida raposa marrom pula sobre o cão preguiçoso, coração e ação",
    "ru": "Съешь же ещё этих мягких французских булок, да выпей чаю",
    "uk": "Чуєш їх, доцю, га? Кумедна ж ти, прощайся без ґольфів",
    "zh": "天地玄黄，宇宙洪荒。们国发现关于设备",
}


def _recorded():
    found = re.findall(r"^(\S+\.ttf)\n(?:  .*\n)*?  sha256:\s+([0-9a-f]{64})", SOURCES.read_text(encoding="utf-8"),
                       re.M)
    return dict(found)


def test_font_files_match_their_pinned_digest():
    recorded = _recorded()
    assert set(recorded) == set(pdf.FONTS) == {p.name for p in pdf.FONT_DIR.glob("*.ttf")}
    for name, digest in recorded.items():
        assert hashlib.sha256((pdf.FONT_DIR / name).read_bytes()).hexdigest() == digest, name
    # each licence text sits next to the fonts
    for licence in ("LICENSE-DejaVu.txt", "LICENSE-OFL-NotoSansSC.txt"):
        assert licence in SOURCES.read_text(encoding="utf-8")
        assert (pdf.FONT_DIR / licence).stat().st_size > 1000


def test_each_language_renders_without_missing_glyph(caplog):
    covered = set()
    for name in pdf.FONTS:
        covered |= set(TTFont(pdf.FONT_DIR / name).getBestCmap())
    for lang, sentence in WITNESS.items():
        assert {ord(c) for c in sentence if c != " "} <= covered, lang
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            data = pdf.render(Report("fleet_posture", "Report", "", [(lang, sentence)], [], lang))
        assert [r.getMessage() for r in caplog.records if r.name.startswith("fpdf")] == [], lang
        assert sentence in pdf_text(data), lang


def test_fonts_come_from_the_package_only(monkeypatch):
    for bad in ("../fonts/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSerif.ttf",
                "fonts/DejaVuSans.ttf", "", "DejaVuSans.ttf/../DejaVuSans.ttf"):
        with pytest.raises(pdf.FontError):
            pdf.font_file(bad)
    assert pdf.font_file("DejaVuSans.ttf").parent == pdf.FONT_DIR
    loaded = []
    original = FPDF.add_font

    def spy(self, family=None, style="", fname=None, *args, **kwargs):
        loaded.append(pathlib.Path(fname))
        return original(self, family, style, fname, *args, **kwargs)

    monkeypatch.setattr(FPDF, "add_font", spy)
    pdf.render(Report("fleet_posture", "Report", "", [("a", "b")], [], "en"))
    assert loaded and all(p.parent == pdf.FONT_DIR for p in loaded)


def test_a_character_no_font_has_is_named_not_dropped(caplog):
    covered = set()
    for name in pdf.FONTS:
        covered |= set(TTFont(pdf.FONT_DIR / name).getBestCmap())
    assert not {ord(c) for c in "한국어鿏𠀀"} & covered
    with caplog.at_level(logging.WARNING):
        data = pdf.render(Report("fleet_posture", "Report", "", [("name", "a한국어 鿏 𠀀b é 中")], [], "en"))
    assert [r.getMessage() for r in caplog.records if r.name.startswith("fpdf")] == []
    assert "a\\ud55c\\uad6d\\uc5b4 \\u9fcf \\U00020000b é 中" in pdf_text(data)
