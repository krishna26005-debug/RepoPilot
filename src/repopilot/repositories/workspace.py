"""Disposable per-run workspaces built with `git worktree`.

A worktree gives *file isolation only*: the original checkout and its HEAD are
untouched and patches are applied to a separate directory. It is NOT a security
boundary; repository code is never executed on the host (see sandbox/).
"""

from __future__ import annotations

import shutil
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..utils.gitcmd import GitError, git


class WorkspaceError(RuntimeError):
    pass


@dataclass
class Workspace:
    run_id: str
    path: Path
    repo_path: Path
    base_commit: str
    created_at: str
    state: str = "active"  # active | removed

    def to_dict(self) -> dict:
        return {"run_id": self.run_id, "path_name": self.path.name, "base_commit": self.base_commit,
                "created_at": self.created_at, "state": self.state}


def _on_rm_error(func, path, _exc):
    Path(path).chmod(stat.S_IWRITE)
    func(path)


class WorkspaceManager:
    def __init__(self, root: Path):
        self.root = Path(root)

    def create(self, repo_path: Path, base_commit: str, run_id: str) -> Workspace:
        if not run_id.replace("-", "").isalnum():
            raise WorkspaceError("invalid run id")
        self.root.mkdir(parents=True, exist_ok=True)
        repo_path = Path(repo_path).resolve()
        target = (self.root / run_id).resolve()
        if repo_path in target.parents or target == repo_path:
            raise WorkspaceError("workspace may not live inside the source repository")
        if target.exists():
            raise WorkspaceError(f"workspace {run_id} already exists")
        try:
            git(["-c", "core.autocrlf=false", "worktree", "add", "--detach", str(target), base_commit], repo_path)
        except GitError as exc:
            raise WorkspaceError(f"could not create worktree: {exc}") from exc
        head = git(["rev-parse", "HEAD"], target).strip()
        if head != base_commit:
            raise WorkspaceError("worktree HEAD does not match base commit")
        return Workspace(run_id, target, repo_path, base_commit, datetime.now(timezone.utc).isoformat())

    def diff(self, ws: Workspace) -> str:
        return git(["-c", "core.autocrlf=false", "diff", "--no-color", "--no-ext-diff", ws.base_commit], ws.path)

    def reset(self, ws: Workspace) -> None:
        """Discard all changes in the workspace (used between patch attempts)."""
        git(["checkout", "--force", ws.base_commit, "--", "."], ws.path)
        git(["clean", "-fdq"], ws.path)

    def cleanup(self, ws: Workspace) -> None:
        if ws.state == "removed":
            return
        try:
            git(["worktree", "remove", "--force", str(ws.path)], ws.repo_path)
        except GitError:
            if ws.path.exists():
                shutil.rmtree(ws.path, onerror=_on_rm_error)
        try:
            git(["worktree", "prune"], ws.repo_path)
        except GitError:
            pass
        ws.state = "removed"
