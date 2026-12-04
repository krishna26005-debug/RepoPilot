from taskboard.handlers import create_task
from taskboard.store import InMemoryTaskStore


def test_string_priority_is_422():
    assert create_task(InMemoryTaskStore(), {"title": "Deploy", "priority": "high"}).status == 422
