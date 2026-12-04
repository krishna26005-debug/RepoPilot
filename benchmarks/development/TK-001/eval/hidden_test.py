from textkit.stats import average_word_length


def test_punctuation_only():
    assert average_word_length("!!! ...") == 0.0


def test_normal_text_unchanged():
    assert average_word_length("ab abcd") == 3.0
