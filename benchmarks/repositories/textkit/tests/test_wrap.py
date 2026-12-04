import pytest

from textkit.wrap import wrap


def test_short_text_single_line():
    assert wrap("hello world", 40) == ["hello world"]


def test_wraps_long_text():
    assert wrap("aaa bbb ccc ddd", 8) == ["aaa bbb", "ccc ddd"]


def test_bad_width():
    with pytest.raises(ValueError):
        wrap("x", 0)
