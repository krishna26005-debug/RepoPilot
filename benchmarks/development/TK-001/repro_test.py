from textkit.stats import average_word_length


def test_empty_text_returns_zero():
    assert average_word_length("") == 0.0
