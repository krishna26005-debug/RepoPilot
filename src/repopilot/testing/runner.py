"""Controlled test execution through the sandbox.

Repository tests are never run on the host. If the sandbox is unavailable the
result is `not_run`, never a silent fallback.
"""

from __future__ import annotations

import base64
import io
import tarfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from ..config import Limits
from ..sandbox.docker_runner import DockerSandbox, SandboxUnavailable
from ..utils.paths import safe_join
from ..utils.redact import redact
from .commands import TestCommand

STATUSES = ("passed", "failed", "timed_out", "no_tests_collected", "error", "environment_error", "not_run")


@dataclass
class TestResult:
    __test__ = False  # not a pytest test class

    command_id: str
    kind: str
    phase: str  # before_patch | after_patch | evaluation
    command: str
    status: str
    exit_code: Optional[int] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    duration_s: float = 0.0
    counts: Dict[str, int] = field(default_factory=dict)
    tests: List[dict] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    detail: str = ""
    environment: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def classify(exit_code: Optional[int], timed_out: bool, tests: Optional[list]) -> str:
    if timed_out:
        return "timed_out"
    if exit_code == 5:
        return "no_tests_collected"
    counts = count_outcomes(tests)
    if exit_code == 0:
        return "passed" if counts.get("passed", 0) > 0 else "no_tests_collected"
    if exit_code == 1:
        return "failed"
    return "error"  # 2 interrupted/collection error, 3 internal, 4 usage, signals


def count_outcomes(tests: Optional[list]) -> Dict[str, int]:
    counts: Dict[str, int] = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for t in tests or []:
        counts[t["outcome"]] = counts.get(t["outcome"], 0) + 1
    return counts


def _iso(ts: Optional[float]) -> Optional[str]:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else None


def build_archive(root: Path, files: Iterable[str]) -> str:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in sorted(set(files)):
            path = safe_join(root, rel)
            if not path.is_file():
                continue
            data = path.read_bytes()
            info = tarfile.TarInfo(rel)
            info.size = len(data)
            info.mode = 0o644
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    return base64.b64encode(buf.getvalue()).decode("ascii")


@dataclass
class SearchOutcome:
    ok: bool
    error: str
    candidates: List[dict]
    duration_s: float
    first_passing: Optional[str] = None


class TestRunner:
    __test__ = False  # not a pytest test class

    def __init__(self, sandbox: Optional[DockerSandbox], limits: Limits = Limits()):
        self.sandbox = sandbox
        self.limits = limits

    def available(self) -> dict:
        if self.sandbox is None:
            return {"available": False, "reason": "no sandbox configured"}
        return self.sandbox.status()

    def run(self, workspace: Path, files: Iterable[str], commands: List[TestCommand], phase: str,
            extra_files: Optional[Dict[str, str]] = None, patch: Optional[str] = None) -> List[TestResult]:
        def not_run(reason: str, status: str = "not_run") -> List[TestResult]:
            return [TestResult(c.id, c.kind, phase, c.display(), status, detail=reason) for c in commands]

        if self.sandbox is None:
            return not_run("no isolated sandbox available; untrusted tests are not executed on the host")
        job = {"archive_b64": build_archive(workspace, files), "extra_files": extra_files or {},
               "commands": [{"id": c.id, "argv": c.argv(), "timeout_s": c.timeout_s} for c in commands],
               "patch": patch, "max_output_chars": 12_000}
        try:
            run = self.sandbox.run_job(job, timeout_s=sum(c.timeout_s for c in commands) + 60)
        except SandboxUnavailable as exc:
            return not_run(str(exc))
        if not run.ok or not run.result:
            return not_run(redact(run.error) or "sandbox failure", "timed_out" if run.timed_out else "environment_error")
        env = {**run.isolation, "container": run.container, "python": run.result.get("python"),
               "uid": run.result.get("uid")}
        out = []
        for cmd, raw in zip(commands, run.result["commands"]):
            tests = raw.get("tests") or []
            out.append(TestResult(
                cmd.id, cmd.kind, phase, cmd.display(), classify(raw["exit_code"], raw["timed_out"], tests),
                raw["exit_code"], _iso(raw["started_at"]), _iso(raw["ended_at"]), raw["duration_s"],
                count_outcomes(tests), tests, redact(raw["stdout"]), redact(raw["stderr"]), "", env))
        return out

    def search(self, workspace: Path, files: Iterable[str], candidates: List[dict], commands: List[TestCommand],
               extra_files: Optional[Dict[str, str]] = None, budget_s: Optional[int] = None) -> SearchOutcome:
        if self.sandbox is None:
            return SearchOutcome(False, "no isolated sandbox available", [], 0.0)
        budget = budget_s or self.limits.search_budget_s
        job = {"archive_b64": build_archive(workspace, files), "extra_files": extra_files or {},
               "commands": [{"id": c.id, "argv": c.argv(), "timeout_s": c.timeout_s} for c in commands],
               "candidates": candidates, "stop_on_first_pass": True, "budget_s": budget}
        run = self.sandbox.run_job(job, timeout_s=budget + 90)
        if not run.ok or not run.result:
            return SearchOutcome(False, redact(run.error) or "sandbox failure", [], run.duration_s)
        cands = run.result["candidates"]
        first = next((c["id"] for c in cands if c.get("passed")), None)
        return SearchOutcome(True, "", cands, run.duration_s, first)
