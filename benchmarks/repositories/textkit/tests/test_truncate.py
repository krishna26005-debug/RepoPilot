from textkit.truncate import truncate


def test_short_unchanged():
    assert truncate("hi", 10) == "hi"


def test_long_truncated():
    assert truncate("hello wonderful world", 10) == "hello w..."
