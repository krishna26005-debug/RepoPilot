from taskboard.pagination import paginate


def test_every_item_once():
    seen = []
    for p in range(1, 4):
        seen += paginate(list(range(45)), p, 20)["items"]
    assert seen == list(range(45))


def test_last_page_partial():
    assert paginate(list(range(45)), 3, 20)["items"] == list(range(40, 45))
