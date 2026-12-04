from textkit.stats import average_word_length, reading_time_minutes, word_count


def test_word_count():
    assert word_count("one two three") == 3


def test_average_word_length():
    assert average_word_length("ab abcd") == 3.0


def test_reading_time_exact():
    assert reading_time_minutes("w " * 400) == 2
