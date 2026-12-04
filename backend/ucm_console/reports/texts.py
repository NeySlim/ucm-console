"""The words of the reports: one JSON file per language, English when a language or a key is missing."""
import json
import re
from pathlib import Path

FALLBACK = "en"
# The ten languages of the console's interface; a report is offered only in the ones whose file is complete
ALL_LANGUAGES = ("en", "fr", "de", "es", "it", "ja", "pt", "ru", "uk", "zh")
_DIR = Path(__file__).resolve().parent / "locales"
_cache = {}
# a test turns it on to see a missing key as an error instead of a bare key in a report
STRICT = False


def _load(lang):
    if lang not in _cache:
        _cache[lang] = json.loads((_DIR / f"{lang}.json").read_text(encoding="utf-8"))
    return _cache[lang]


def _keys(data):
    return {re.sub(r"_(zero|one|two|few|many|other)$", "", k) for k in data}


def _complete(lang):
    path = _DIR / f"{lang}.json"
    if not path.is_file():
        return False
    try:
        mine = _keys(json.loads(path.read_text(encoding="utf-8")))
        return mine >= _keys(json.loads((_DIR / f"{FALLBACK}.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return False


LANGUAGES = tuple(lang for lang in ALL_LANGUAGES if lang == FALLBACK or _complete(lang))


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
    """The CLDR cardinal form of a whole count in `lang` (one, few, many or other)."""
    if lang in ("ja", "zh"):
        return "other"
    if lang in ("ru", "uk"):
        if count % 10 == 1 and count % 100 != 11:
            return "one"
        if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
            return "few"
        return "many"
    # French and Portuguese take the singular for 0 as well
    return "one" if count == 1 or (lang in ("fr", "pt") and count == 0) else "other"


def translator(lang):
    own, fallback = _load(lang), _load(FALLBACK)

    def t(key, **params):
        # a key written in plural forms (key_one, key_other) is chosen by its count
        if isinstance(params.get("count"), int) and f"{key}_other" in fallback:
            own_lang = f"{key}_other" in own
            form = plural(lang if own_lang else FALLBACK, params["count"])
            key = f"{key}_{form}" if f"{key}_{form}" in (own if own_lang else fallback) else f"{key}_other"
        text = own.get(key, fallback.get(key))
        if text is None:
            if STRICT:
                raise KeyError(key)
            return key
        return text.format(**params) if params else text

    return t
