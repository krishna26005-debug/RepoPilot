"""Secret redaction for logs, traces and test output."""

from __future__ import annotations

import os
import re

_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
]
_ASSIGNMENT = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:api[_-]?key|secret|token|password|passwd)[A-Z0-9_]*)(\s*[:=]\s*)(['\"]?)([^\s'\"]{6,})(\3)"
)
_SECRET_ENV_NAME = re.compile(r"(?i)(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)")
REDACTED = "[REDACTED]"


def _env_secret_values() -> list[str]:
    vals = []
    for name, value in os.environ.items():
        if _SECRET_ENV_NAME.search(name) and value and len(value) >= 8:
            vals.append(value)
    return sorted(set(vals), key=len, reverse=True)


def redact(text: str | None) -> str | None:
    """Replace secret-looking substrings with [REDACTED]."""
    if not text:
        return text
    for value in _env_secret_values():
        text = text.replace(value, REDACTED)
    for pat in _PATTERNS:
        text = pat.sub(REDACTED, text)
    text = _ASSIGNMENT.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{REDACTED}{m.group(5)}", text)
    return text


def redact_obj(obj):
    """Recursively redact strings inside dicts/lists."""
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v) for v in obj]
    return obj
