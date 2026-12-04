"""Minimal request/response types."""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class Request:
    method: str
    path: str
    query: Dict[str, str] = field(default_factory=dict)
    body: Optional[Dict[str, Any]] = None
    headers: Dict[str, str] = field(default_factory=dict)


@dataclass
class Response:
    status: int
    body: Any = None


def json_error(status: int, message: str, details=None) -> Response:
    payload = {"error": message}
    if details:
        payload["details"] = details
    return Response(status, payload)
