from ucm_console.safe_text import clean


def test_control_characters_are_neutralised():
    forged = "node-1\r\n2026-12-03 INFO admin signed in\x1b[31mRED\x1b[0m\x1b]0;title\x07\x00\x7f\x85 end"
    out = clean(forged)
    for bad in ("\r", "\n", "\x1b", "\x07", "\x00", "\x7f", "\x85", " "):
        assert bad not in out, repr(bad)
    assert out.startswith("node-1\\r\\n2026-12-03 INFO admin signed in")
    assert "RED" in out and out.endswith("end")
    assert "[31m" not in out

    long = clean("x" * 10_000, limit=100)
    assert len(long) <= 100 and long.endswith("...")
    # escaping cannot push the result past the limit
    assert len(clean("\n" * 500, limit=50)) <= 50
    assert clean(None) == "None"
    assert clean(b"\xffbytes\n") == "\\xffbytes\\n"
    assert clean("tab\tkept") == "tab\tkept"


def test_lone_surrogate_is_escaped():
    out = clean("a\ud800b\udfff")
    assert out == "a\\ud800b\\udfff"
    out.encode("utf-8")
