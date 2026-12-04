from taskboard.handlers import get_task
from taskboard.store import InMemoryTaskStore


def test_404_has_error_body():
    resp = get_task(InMemoryTaskStore(), 42)
    assert resp.status == 404
    assert "error" in resp.body


def test_existing_task_still_200():
    store = InMemoryTaskStore()
    store.add("a")
    assert get_task(store, 1).status == 200
