"""Path safety helpers."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

_DRIVE = re.compile(r"^[A-Za-z]:")


class UnsafePathError(ValueError):
    pass


def normalize_relpath(path: str) -> str:
    """Validate a repository-relative POSIX path and return it normalized.

    Rejects absolute paths, drive letters, backslashes, empty segments, '..',
    and anything under .git.
    """
    if not path or not isinstance(path, str):
        raise UnsafePathError("empty path")
    if "\x00" in path:
        raise UnsafePathError("NUL byte in path")
    if "\\" in path:
        raise UnsafePathError(f"backslash in path: {path!r}")
    if path.startswith("/") or _DRIVE.match(path):
        raise UnsafePathError(f"absolute path not allowed: {path!r}")
    if "" in path.split("/"):
        raise UnsafePathError(f"empty path segment: {path!r}")
    parts = PurePosixPath(path).parts
    if any(p in ("..", "") for p in parts):
        raise UnsafePathError(f"path traversal not allowed: {path!r}")
    parts = tuple(p for p in parts if p != ".")
    if not parts:
        raise UnsafePathError("empty path")
    if parts[0] == ".git":
        raise UnsafePathError(".git internals are off limits")
    return "/".join(parts)


def safe_join(root: Path, relpath: str) -> Path:
    """Join a validated relative path to root and ensure the result stays inside root (symlinks resolved)."""
    rel = normalize_relpath(relpath)
    root_resolved = root.resolve()
    target = (root_resolved / rel).resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise UnsafePathError(f"path escapes workspace: {relpath!r}")
    return target
