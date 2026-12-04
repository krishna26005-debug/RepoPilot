"""In-memory task storage."""

from typing import Dict, List, Optional

from .models import Task


class InMemoryTaskStore:
    def __init__(self):
        self._tasks: Dict[int, Task] = {}
        self._next_id = 1

    def add(self, title: str, status: str = "todo", priority: int = 3) -> Task:
        task = Task(self._next_id, title, status, priority)
        self._tasks[task.id] = task
        self._next_id += 1
        return task

    def get(self, task_id: int) -> Optional[Task]:
        return self._tasks.get(task_id)

    def all(self) -> List[Task]:
        return [self._tasks[k] for k in sorted(self._tasks)]

    def delete(self, task_id: int) -> bool:
        return self._tasks.pop(task_id, None) is not None
