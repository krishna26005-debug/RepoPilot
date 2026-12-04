from textkit.truncate import truncate


def test_one_over_limit():
    assert truncate("hello!", 5) == "he..."


def test_result_never_exceeds_limit():
    for n in range(3, 30):
        assert len(truncate("x" * 40, n)) <= n


def test_exact_limit_unchanged():
    assert truncate("abcdefghij", 10) == "abcdefghij"
