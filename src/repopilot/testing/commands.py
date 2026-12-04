"""Allow-listed test commands.

The only executable command shape is `python -m pytest <fixed flags> <targets>`.
Targets come from a trusted benchmark manifest or a local allowlist, are
validated as repository-relative pytest node ids, and must exist in the
workspace (or be an injected trusted test file).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Literal, Optional

from ..utils.paths import UnsafePathError, normalize_relpath

TARGET_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*(::[A-Za-z0-9_\[\]./-]+)*$")
BASE_FLAGS = ["-q", "-p", "no:cacheprovider", "--no-header", "-rN"]
CommandKind = Literal["reproduction", "regression", "hidden_validation"]


class CommandRejected(ValueError):
    pass


@dataclass
class TestCommand:
    __test__ = False  # not a pytest test class

    id: str
    kind: CommandKind
    targets: List[str]
    timeout_s: int = 60
    description: str = ""

    def argv(self) -> List[str]:
        return ["python", "-m", "pytest", *BASE_FLAGS, f"--junitxml=/tmp/rp-out/{self.id}.xml", *self.targets]

    def display(self) -> str:
        return "python -m pytest -q " + " ".join(self.targets)


def validate_command(cmd: TestCommand, existing_paths: Iterable[str], injected: Iterable[str] = (),
                     max_timeout: int = 300) -> TestCommand:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", cmd.id):
        raise CommandRejected(f"invalid command id {cmd.id!r}")
    if not cmd.targets:
        raise CommandRejected("no test targets")
    if not 1 <= cmd.timeout_s <= max_timeout:
        raise CommandRejected(f"timeout must be between 1 and {max_timeout}s")
    existing = set(existing_paths) | set(injected)
    dirs = {str(Path(p).parent).replace("\\", "/") for p in existing}
    for target in cmd.targets:
        if target.startswith("-") or ".." in target or not TARGET_RE.match(target):
            raise CommandRejected(f"target not allowed: {target!r}")
        path = target.split("::", 1)[0]
        try:
            path = normalize_relpath(path)
        except UnsafePathError as exc:
            raise CommandRejected(str(exc)) from exc
        if path not in existing and path not in dirs and not any(d.startswith(path + "/") for d in dirs):
            raise CommandRejected(f"target {path!r} does not exist in the workspace")
    return cmd
