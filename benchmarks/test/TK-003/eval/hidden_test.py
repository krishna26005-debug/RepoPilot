from textkit.stats import reading_time_minutes


def test_short_note_one_minute():
    assert reading_time_minutes("w " * 50) == 1


def test_empty_zero():
    assert reading_time_minutes("") == 0


def test_exact_multiple():
    assert reading_time_minutes("w " * 400) == 2
