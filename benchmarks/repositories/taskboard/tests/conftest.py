import pytest

from taskboard.store import InMemoryTaskStore


@pytest.fixture
def store():
    s = InMemoryTaskStore()
    s.add("Write docs", "todo", 2)
    s.add("Fix login", "doing", 1)
    s.add("Ship release", "done", 3)
    return s
