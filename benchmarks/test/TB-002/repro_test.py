from taskboard.pagination import paginate


def test_full_page_has_page_size_items():
    assert len(paginate(list(range(45)), 1, 20)["items"]) == 20
