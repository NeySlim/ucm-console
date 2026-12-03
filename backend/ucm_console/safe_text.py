"""Instance data made safe for a log line: bounded, no line break, no terminal escape."""
import re

DEFAULT_LIMIT = 512
_MARK = "..."
# CSI, OSC (ended by BEL or ST) and two-character ESC sequences
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[@-Z\\-_]")
_NAMED = {"\r": "\\r", "\n": "\\n"}


def _escape(ch):
    if ch in _NAMED:
        return _NAMED[ch]
    code = ord(ch)
    if ch == "\t":
        return ch
    if code < 0x20 or code == 0x7F or 0x80 <= code <= 0x9F:
        return f"\\x{code:02x}"
    if code in (0x2028, 0x2029) or 0xD800 <= code <= 0xDFFF:
        return f"\\u{code:04x}"
    return ch


def tokens(value, limit=DEFAULT_LIMIT):
    """What clean writes, one token per character kept: a bound applied to tokens never splits an escape."""
    if isinstance(value, bytes):
        value = value[: limit * 4].decode("utf-8", errors="backslashreplace")
    return [_escape(ch) for ch in _ANSI.sub("", str(value)[: limit * 4])]


def clean(value, limit=DEFAULT_LIMIT):
    text = "".join(tokens(value, limit))
    if len(text) > limit:
        text = text[: max(0, limit - len(_MARK))] + _MARK
    return text
