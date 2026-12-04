"""Patch validation policy: format, paths, size limits and protected files.

A patch is validated *before* it touches the workspace. Every rule failure is
reported; a patch is applied only if there are none.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ..utils.paths import UnsafePathError, normalize_relpath, safe_join
from .unidiff import PatchApplyError, PatchFormatError, apply_file_patch, parse_unified_diff

DEFAULT_PROTECTED = (
    "tests/*", "test/*", "*/tests/*", "*/test/*", "test_*.py", "*/test_*.py", "*_test.py", "conftest.py",
    "*/conftest.py", ".github/*", "setup.py", "setup.cfg", "pyproject.toml", "tox.ini", "noxfile.py",
    "requirements*.txt", ".env*", "*.pem", "*.key",
)


@dataclass(frozen=True)
class PatchPolicy:
    max_files: int = 3
    max_changed_lines: int = 80
    max_bytes: int = 20_000
    allow_new_files: bool = False
    allow_deletions: bool = False
    allowed_suffixes: tuple = (".py",)
    protected_globs: tuple = DEFAULT_PROTECTED


@dataclass
class PatchValidation:
    ok: bool
    errors: List[str] = field(default_factory=list)
    files: List[str] = field(default_factory=list)
    added: int = 0
    removed: int = 0
    new_contents: Dict[str, Optional[str]] = field(default_factory=dict)  # computed, not serialized

    def to_dict(self) -> dict:
        return {"ok": self.ok, "errors": self.errors, "files": self.files, "added": self.added,
                "removed": self.removed}


def is_protected(path: str, globs) -> bool:
    return any(fnmatch.fnmatchcase(path, g) for g in globs)


def validate_patch(diff_text: str, workspace: Path, policy: PatchPolicy = PatchPolicy()) -> PatchValidation:
    """Check a patch against the policy and dry-run it against the workspace files."""
    errors: List[str] = []
    if not isinstance(diff_text, str) or not diff_text.strip():
        return PatchValidation(False, ["patch is empty"])
    if len(diff_text.encode("utf-8")) > policy.max_bytes:
        return PatchValidation(False, [f"patch exceeds {policy.max_bytes} bytes"])
    try:
        file_patches = parse_unified_diff(diff_text)
    except PatchFormatError as exc:
        return PatchValidation(False, [f"invalid patch format: {exc}"])

    files: List[str] = []
    added = removed = 0
    new_contents: Dict[str, Optional[str]] = {}
    for fp in file_patches:
        added += fp.added
        removed += fp.removed
        for header in fp.extended_headers:
            if header.startswith(("rename ", "similarity index", "old mode", "new mode")):
                errors.append(f"unsupported header (renames/mode changes not allowed): {header}")
        if fp.old_path and fp.new_path and fp.old_path != fp.new_path:
            errors.append(f"renames are not allowed: {fp.old_path} -> {fp.new_path}")
            continue
        try:
            rel = normalize_relpath(fp.path)
            target = safe_join(workspace, rel)
        except UnsafePathError as exc:
            errors.append(f"rejected path {fp.path!r}: {exc}")
            continue
        files.append(rel)
        if is_protected(rel, policy.protected_globs):
            errors.append(f"{rel}: protected file (tests, build and CI config cannot be modified)")
        if policy.allowed_suffixes and not rel.endswith(tuple(policy.allowed_suffixes)):
            errors.append(f"{rel}: only {', '.join(policy.allowed_suffixes)} files may be changed")
        if fp.is_new_file and not policy.allow_new_files:
            errors.append(f"{rel}: creating new files is not allowed")
        if fp.is_deletion and not policy.allow_deletions:
            errors.append(f"{rel}: deleting files is not allowed")
        if target.is_symlink():
            errors.append(f"{rel}: symlinks cannot be patched")
        original = None
        if target.exists():
            if not target.is_file():
                errors.append(f"{rel}: not a regular file")
                continue
            original = target.read_bytes().decode("utf-8", errors="replace")
        try:
            new_contents[rel] = apply_file_patch(new_contents.get(rel, original), fp)
        except PatchApplyError as exc:
            errors.append(f"patch does not apply: {exc}")

    if len(set(files)) > policy.max_files:
        errors.append(f"patch touches {len(set(files))} files (limit {policy.max_files})")
    if added + removed > policy.max_changed_lines:
        errors.append(f"patch changes {added + removed} lines (limit {policy.max_changed_lines})")
    if added + removed == 0:
        errors.append("patch contains no changes")
    return PatchValidation(not errors, errors, sorted(set(files)), added, removed, new_contents)


def apply_validated_patch(validation: PatchValidation, workspace: Path) -> List[str]:
    """Write the dry-run results of a validated patch into the workspace."""
    if not validation.ok:
        raise PatchApplyError("refusing to apply a patch that failed validation")
    written = []
    for rel, content in validation.new_contents.items():
        target = safe_join(workspace, rel)
        if content is None:
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="") as fh:
                fh.write(content)
        written.append(rel)
    return written
