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


def _weight(params):
    for param in params:
        name, _, value = param.partition("=")
        if name.strip().lower() == "q":
            try:
                return float(value.strip())
            except ValueError:
                return 1.0
    return 1.0


def _accepted(accept):
    """The tags of an Accept-Language header, heaviest first (RFC 9110 12.5.4); q=0 means not acceptable."""
    weighted = []
    for entry in re.split(r"\s*,\s*", accept or ""):
        tag, *params = entry.split(";")
        weight = _weight(params)
        if weight > 0:
            weighted.append((weight, tag))
    return [tag for _, tag in sorted(weighted, key=lambda item: -item[0])]


def resolve(requested=None, accept=None):
    """The language of a report: the interface's own choice, else the browser's, else English."""
    for raw in (requested, *_accepted(accept)):
        if not isinstance(raw, str):
            continue
        tag = raw.split(";", 1)[0].strip().lower().split("-", 1)[0]
        if tag in LANGUAGES:
            return tag
    return FALLBACK


def plural(lang, count):
    """The CLDR form of a count: French takes the singular for 0 and 1, English for 1 only."""
    return "one" if count == 1 or (lang == "fr" and count == 0) else "other"


def translator(lang):
    own, fallback = _load(lang), _load(FALLBACK)

    def t(key, **params):
        # a key written in plural forms (key_one, key_other) is chosen by its count
        if isinstance(params.get("count"), int) and f"{key}_other" in fallback:
            key = f"{key}_{plural(lang if f'{key}_other' in own else FALLBACK, params['count'])}"
        text = own.get(key, fallback.get(key))
        if text is None:
            if STRICT:
                raise KeyError(key)
            return key
        return text.format(**params) if params else text

    return t
