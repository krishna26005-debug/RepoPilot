"""Repository inspection: base commit, file inventory and exclusions.

The inventory is read from the git tree of the base commit (`git ls-tree`), not
from the working directory, so uncommitted local changes never leak in and the
original checkout is never modified.
"""

from __future__ import annotations

import fnmatch
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import List, Optional

from ..utils.gitcmd import GitError, git

EXCLUDED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", ".env", "node_modules", "__pycache__", ".tox", ".nox",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", "dist", "build", "site-packages", ".eggs", ".idea", ".vscode",
}
SECRET_GLOBS = (
    ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*", "*.keystore",
    "credentials*.json", "secrets*.json", "*.secret", ".netrc", ".pypirc", "*.sqlite", "*.sqlite3", "*.db",
)
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".pdf", ".zip", ".gz", ".tar", ".tgz", ".7z", ".whl",
    ".exe", ".dll", ".so", ".dylib", ".pyc", ".pyo", ".bin", ".pkl", ".pickle", ".npy", ".npz", ".parquet",
    ".woff", ".woff2", ".ttf", ".mp3", ".mp4", ".mov", ".onnx", ".pt", ".h5",
}


class InvalidRepository(ValueError):
    pass


@dataclass
class FileEntry:
    path: str
    size: int
    included: bool
    reason: str = ""


@dataclass
class RepoSnapshot:
    name: str
    path: str
    base_commit: str
    files: List[FileEntry] = field(default_factory=list)

    @property
    def included(self) -> List[FileEntry]:
        return [f for f in self.files if f.included]

    @property
    def excluded(self) -> List[FileEntry]:
        return [f for f in self.files if not f.included]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["included_count"] = len(self.included)
        d["excluded_count"] = len(self.excluded)
        return d


def exclusion_reason(path: str, size: int, max_bytes: int) -> str:
    parts = PurePosixPath(path).parts
    for part in parts[:-1]:
        if part in EXCLUDED_DIRS or part.endswith(".egg-info"):
            return f"excluded directory: {part}"
    name = parts[-1]
    if any(fnmatch.fnmatch(name, g) for g in SECRET_GLOBS):
        return "possible secret / credential file"
    if PurePosixPath(name).suffix.lower() in BINARY_SUFFIXES:
        return "binary file"
    if size > max_bytes:
        return f"file larger than {max_bytes} bytes"
    return ""


def inspect_repository(repo_path: Path, commit: Optional[str] = None, max_file_bytes: int = 200_000,
                       max_files: int = 2000, name: Optional[str] = None) -> RepoSnapshot:
    repo_path = Path(repo_path)
    if not repo_path.is_dir():
        raise InvalidRepository(f"{repo_path} is not a directory")
    try:
        base = git(["rev-parse", "--verify", f"{commit or 'HEAD'}^{{commit}}"], repo_path).strip()
    except GitError as exc:
        raise InvalidRepository(f"cannot resolve commit {commit or 'HEAD'!r} in {repo_path.name}: {exc}") from exc
    listing = git(["ls-tree", "-r", "-l", "-z", base], repo_path)
    files: List[FileEntry] = []
    for record in listing.split("\x00"):
        if not record:
            continue
        meta, path = record.split("\t", 1)
        mode, kind, _sha, size = meta.split()
        if kind != "blob":
            files.append(FileEntry(path, 0, False, f"unsupported object type: {kind}"))
            continue
        size_i = int(size) if size.isdigit() else 0
        if mode == "120000":
            files.append(FileEntry(path, size_i, False, "symlink"))
            continue
        reason = exclusion_reason(path, size_i, max_file_bytes)
        files.append(FileEntry(path, size_i, not reason, reason))
    included = 0
    for f in files:
        if f.included:
            included += 1
            if included > max_files:
                f.included, f.reason = False, f"file limit ({max_files}) reached"
    return RepoSnapshot(name or repo_path.name, repo_path.name, base, files)
