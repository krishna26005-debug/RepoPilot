from taskboard.handlers import list_tasks
from taskboard.store import InMemoryTaskStore


def test_filter_each_status():
    store = InMemoryTaskStore()
    for i, s in enumerate(["todo", "doing", "done", "done"]):
        store.add(f"t{i}", s)
    assert list_tasks(store, {"status": "done"}).body["total"] == 2
    assert list_tasks(store, {"status": "todo"}).body["total"] == 1
    assert list_tasks(store, {}).body["total"] == 4
