"""HTTP handlers for the task API."""

from .http import Response, json_error
from .models import VALID_STATUSES, validate_task_payload
from .pagination import PaginationError, paginate
from .store import InMemoryTaskStore


def get_task(store: InMemoryTaskStore, task_id: int) -> Response:
    task = store.get(task_id)
    if task is None:
        return json_error(404, f"task {task_id} not found")
    return Response(200, task.to_dict())


def create_task(store: InMemoryTaskStore, body) -> Response:
    errors = validate_task_payload(body)
    if errors:
        return json_error(422, "invalid task", errors)
    task = store.add(body["title"].strip(), body.get("status", "todo"), body.get("priority", 3))
    return Response(201, task.to_dict())


def list_tasks(store: InMemoryTaskStore, query: dict) -> Response:
    status = query.get("status")
    if status is not None and status not in VALID_STATUSES:
        return json_error(400, f"unknown status filter: {status}")
    tasks = [t for t in store.all() if status is None or t.status == status]
    try:
        page = paginate(
            [t.to_dict() for t in tasks],
            int(query.get("page", 1)),
            int(query.get("page_size", 20)),
        )
    except (PaginationError, ValueError) as exc:
        return json_error(400, str(exc))
    return Response(200, page)


def delete_task(store: InMemoryTaskStore, task_id: int) -> Response:
    if not store.delete(task_id):
        return json_error(404, f"task {task_id} not found")
    return Response(204, None)
