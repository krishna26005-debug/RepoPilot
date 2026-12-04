"""Tiny regex router dispatching requests to handlers."""

import re

from . import handlers
from .http import Request, Response, json_error
from .store import InMemoryTaskStore

_TASK_ID = re.compile(r"^/tasks/(\d+)$")


def dispatch(store: InMemoryTaskStore, request: Request) -> Response:
    if request.path == "/tasks":
        if request.method == "GET":
            return handlers.list_tasks(store, request.query)
        if request.method == "POST":
            return handlers.create_task(store, request.body)
        return json_error(405, "method not allowed")
    match = _TASK_ID.match(request.path)
    if match:
        task_id = int(match.group(1))
        if request.method == "GET":
            return handlers.get_task(store, task_id)
        if request.method == "DELETE":
            return handlers.delete_task(store, task_id)
        return json_error(405, "method not allowed")
    return json_error(404, "route not found")
