"""Task model and payload validation."""

from dataclasses import asdict, dataclass
from typing import Dict, List

VALID_STATUSES = ("todo", "doing", "done")
MAX_TITLE_LENGTH = 200


@dataclass
class Task:
    id: int
    title: str
    status: str = "todo"
    priority: int = 3

    def to_dict(self) -> Dict:
        return asdict(self)


def validate_task_payload(payload) -> List[str]:
    """Return a list of human-readable validation errors (empty when valid)."""
    if not isinstance(payload, dict):
        return ["body must be a JSON object"]
    errors = []
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append("title is required")
    elif len(title) > MAX_TITLE_LENGTH:
        errors.append(f"title must be at most {MAX_TITLE_LENGTH} characters")
    status = payload.get("status", "todo")
    if status not in VALID_STATUSES:
        errors.append(f"status must be one of {', '.join(VALID_STATUSES)}")
    priority = payload.get("priority", 3)
    if not isinstance(priority, int) or isinstance(priority, bool):
        errors.append("priority must be an integer")
    elif not 1 <= priority <= 5:
        errors.append("priority must be between 1 and 5")
    return errors
