from taskboard.handlers import list_tasks
from taskboard.store import InMemoryTaskStore


def test_status_filter_returns_matching_tasks():
    store = InMemoryTaskStore()
    store.add("a", "todo")
    store.add("b", "done")
    body = list_tasks(store, {"status": "done"}).body
    assert [t["title"] for t in body["items"]] == ["b"]
