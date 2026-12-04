from taskboard.http import Request
from taskboard.router import dispatch
from taskboard.store import InMemoryTaskStore


def test_unknown_task_returns_404():
    resp = dispatch(InMemoryTaskStore(), Request("GET", "/tasks/999"))
    assert resp.status == 404
