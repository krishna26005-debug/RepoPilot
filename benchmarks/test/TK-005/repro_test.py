from textkit.wrap import wrap


def test_line_of_exact_width_fits():
    assert wrap("aaa bbb", 7) == ["aaa bbb"]
