"""Approved repositories.

RepoPilot only operates on (a) the project's prepared sample repositories and
(b) local repositories inside directories listed in REPOPILOT_ALLOWED_ROOTS.
Everything else is rejected.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List

from ..config import Settings, get_settings


class RepositoryNotApproved(PermissionError):
    pass


class RepositoryUnavailable(FileNotFoundError):
    pass


@dataclass(frozen=True)
class ApprovedRepository:
    name: str
    path: Path
    kind: str  # "sample" or "local"


def sample_repositories(settings: Settings | None = None) -> List[ApprovedRepository]:
    settings = settings or get_settings()
    if not settings.repos_dir.exists():
        return []
    return [
        ApprovedRepository(p.name, p, "sample")
        for p in sorted(settings.repos_dir.iterdir())
        if p.is_dir() and (p / ".git").exists()
    ]


def resolve_repository(name_or_path: str, settings: Settings | None = None) -> ApprovedRepository:
    """Resolve a sample name or a local path to an approved repository, or raise."""
    settings = settings or get_settings()
    for repo in sample_repositories(settings):
        if repo.name == name_or_path:
            return repo
    candidate = Path(name_or_path)
    if not candidate.is_absolute():
        raise RepositoryNotApproved(f"unknown sample repository {name_or_path!r}")
    resolved = candidate.resolve()
    if not any(resolved == root or root in resolved.parents for root in settings.allowed_roots):
        raise RepositoryNotApproved(
            f"{resolved} is not inside an approved root (set REPOPILOT_ALLOWED_ROOTS to allow local repositories)")
    if not resolved.is_dir():
        raise RepositoryUnavailable(f"{resolved} does not exist or is not a directory")
    if not (resolved / ".git").exists():
        raise RepositoryUnavailable(f"{resolved} is not a git repository")
    return ApprovedRepository(resolved.name, resolved, "local")
