from textkit.stats import reading_time_minutes


def test_rounds_up():
    assert reading_time_minutes("w " * 250) == 2
