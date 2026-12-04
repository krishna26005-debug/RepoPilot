"""Patch strategy interface shared by deterministic and model-backed strategies."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Protocol

from ..config import Limits
from ..indexing.index import RepoIndex
from ..patches.policy import PatchPolicy
from ..retrieval.base import IssueInput, RetrievalResult
from ..testing.commands import TestCommand
from ..testing.runner import TestRunner
from ..tracing.trace import TraceRecorder


@dataclass
class PatchContext:
    issue: IssueInput
    index: RepoIndex
    retrieval: RetrievalResult
    workspace: Path
    files: List[str]
    runner: TestRunner
    commands: List[TestCommand]
    extra_files: Dict[str, str]
    reproduced: Optional[bool]
    limits: Limits
    policy: PatchPolicy
    trace: TraceRecorder


@dataclass
class PatchProposal:
    status: str  # proposed | no_patch | needs_clarification | error
    diff: str = ""
    rationale: str = ""
    question: str = ""
    metadata: dict = field(default_factory=dict)
    usage: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class PatchStrategy(Protocol):
    name: str
    label: str
    uses_model: bool

    def describe(self) -> dict: ...

    def propose(self, ctx: PatchContext) -> PatchProposal: ...

    def revise(self, ctx: PatchContext, previous: PatchProposal, feedback: str) -> Optional[PatchProposal]: ...
