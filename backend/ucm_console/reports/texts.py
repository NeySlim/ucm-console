"""The words of the reports: one JSON file per language, English when a language or a key is missing."""
import json
import re
from pathlib import Path

FALLBACK = "en"
LANGUAGES = ("en", "fr")
_DIR = Path(__file__).resolve().parent / "locales"
_cache = {}
# a test turns it on to see a missing key as an error instead of a bare key in a report
STRICT = False


def _load(lang):
    if lang not in _cache:
        _cache[lang] = json.loads((_DIR / f"{lang}.json").read_text(encoding="utf-8"))
    return _cache[lang]


def resolve(requested=None, accept=None):
    """The language of a report: the interface's own choice, else the browser's, else English."""
    for raw in (requested, *re.split(r"\s*,\s*", accept or "")):
        if not isinstance(raw, str):
            continue
        tag = raw.split(";", 1)[0].strip().lower().split("-", 1)[0]
        if tag in LANGUAGES:
            return tag
    return FALLBACK


def translator(lang):
    own, fallback = _load(lang), _load(FALLBACK)

    def t(key, **params):
        text = own.get(key, fallback.get(key))
        if text is None:
            if STRICT:
                raise KeyError(key)
            return key
        return text.format(**params) if params else text

    return t
