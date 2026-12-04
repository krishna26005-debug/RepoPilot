import pytest

from taskboard.pagination import PaginationError, paginate


def test_first_page():
    out = paginate(list(range(10)), 1, 20)
    assert out["items"] == list(range(10))
    assert out["pages"] == 1


def test_bad_page():
    with pytest.raises(PaginationError):
        paginate([1], 0, 10)


def test_empty():
    assert paginate([], 1, 10)["pages"] == 0
