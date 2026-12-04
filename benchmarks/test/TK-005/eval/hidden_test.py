from textkit.wrap import wrap


def test_never_exceeds_width():
    text = "the quick brown fox jumps over the lazy dog " * 3
    for w in range(5, 30):
        assert all(len(line) <= w for line in wrap(text, w))


def test_one_over_wraps():
    assert wrap("aaa bbbb", 7) == ["aaa", "bbbb"]


def test_exact_width_line_kept_together():
    assert wrap("hello world", 11) == ["hello world"]
