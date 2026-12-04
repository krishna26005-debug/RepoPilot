from textkit.truncate import truncate


def test_exact_length_unchanged():
    assert truncate("hello", 5) == "hello"
