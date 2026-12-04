"""Benchmark manifest and case loading.

Agent-visible data:   <case>/issue.json, <case>/repro_test.py
Evaluator-only data:  <case>/eval/eval.json (gold files, bug injection),
                      <case>/eval/hidden_test.py
`BenchmarkCase.agent_issue()` is the only path by which case data reaches the
workflow, and it reads agent-visible files only.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Dict, List, Optional

from ..config import BENCHMARK_DIR
from ..retrieval.base import IssueInput
from ..testing.commands import TestCommand

MANIFEST = BENCHMARK_DIR / "manifests" / "benchmark_v1.json"
SPLIT_DIRS = {"development": "development", "test": "test"}


class BenchmarkError(ValueError):
    pass


@dataclass
class BenchmarkCase:
    case_id: str
    split: str
    case_dir: Path
    manifest: dict

    @cached_property
    def issue(self) -> dict:
        return json.loads((self.case_dir / "issue.json").read_text(encoding="utf-8"))

    @property
    def repository(self) -> str:
        return self.issue["repository"]

    @property
    def repro_test(self) -> Optional[str]:
        p = self.case_dir / "repro_test.py"
        return p.read_text(encoding="utf-8") if p.exists() else None

    def agent_issue(self) -> IssueInput:
        i = self.issue
        return IssueInput(self.case_id, i["title"], i["body"], list(i.get("reproduction_steps", [])),
                          i.get("expected_behavior", ""), self.repro_test)

    # ----- evaluator-only below: never pass these to the workflow -----------
    def load_eval(self) -> dict:
        return json.loads((self.case_dir / "eval" / "eval.json").read_text(encoding="utf-8"))

    def hidden_test(self) -> Optional[str]:
        p = self.case_dir / "eval" / "hidden_test.py"
        return p.read_text(encoding="utf-8") if p.exists() else None

    # ----- trusted test commands from the manifest --------------------------
    def reproduction_command(self) -> Optional[TestCommand]:
        if not self.repro_test:
            return None
        spec = self.manifest["test_commands"]["reproduction"]
        return TestCommand("reproduction", "reproduction", list(spec["targets"]), spec["timeout_s"],
                           "user-supplied reproduction test")

    def regression_command(self) -> TestCommand:
        spec = self.manifest["test_commands"]["regression"]
        return TestCommand("regression", "regression", list(spec["targets"]), spec["timeout_s"],
                           "repository's existing test suite")

    def hidden_command(self) -> Optional[TestCommand]:
        if not self.hidden_test():
            return None
        spec = self.manifest["test_commands"]["hidden_validation"]
        return TestCommand("hidden", "hidden_validation", list(spec["targets"]), spec["timeout_s"],
                           "held-back validation tests (evaluator only)")

    def repro_files(self) -> Dict[str, str]:
        if not self.repro_test:
            return {}
        return {self.manifest["test_commands"]["reproduction"]["injected_as"]: self.repro_test}

    def hidden_files(self) -> Dict[str, str]:
        h = self.hidden_test()
        return {self.manifest["test_commands"]["hidden_validation"]["injected_as"]: h} if h else {}


def load_manifest(path: Path = MANIFEST) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_cases(split: Optional[str] = None, manifest_path: Path = MANIFEST) -> List[BenchmarkCase]:
    manifest = load_manifest(manifest_path)
    cases = []
    for split_name, ids in manifest["splits"].items():
        if split and split_name != split:
            continue
        for cid in ids:
            cdir = manifest_path.parent.parent / SPLIT_DIRS[split_name] / cid
            if not (cdir / "issue.json").exists():
                raise BenchmarkError(f"case {cid} missing issue.json at {cdir}")
            cases.append(BenchmarkCase(cid, split_name, cdir, manifest))
    return cases


def get_case(case_id: str) -> BenchmarkCase:
    for c in load_cases():
        if c.case_id == case_id:
            return c
    raise BenchmarkError(f"unknown case {case_id!r}")


def validate_benchmark(manifest_path: Path = MANIFEST) -> List[str]:
    """Return a list of problems (empty when the benchmark is consistent)."""
    problems = []
    manifest = load_manifest(manifest_path)
    all_ids = [c for ids in manifest["splits"].values() for c in ids]
    if len(all_ids) != len(set(all_ids)):
        problems.append("duplicate case ids across splits")
    split_sets = [set(v) for v in manifest["splits"].values()]
    for i in range(len(split_sets)):
        for j in range(i + 1, len(split_sets)):
            if split_sets[i] & split_sets[j]:
                problems.append("splits overlap")
    repos = {r["name"] for r in manifest["repositories"]}
    for case in load_cases(manifest_path=manifest_path):
        ev = case.load_eval()
        if ev["case_id"] != case.case_id or case.issue["case_id"] != case.case_id:
            problems.append(f"{case.case_id}: id mismatch")
        if ev["split"] != case.split:
            problems.append(f"{case.case_id}: split mismatch ({ev['split']} vs {case.split})")
        if case.repository not in repos:
            problems.append(f"{case.case_id}: unknown repository")
        if ev["expected_outcome"] == "patch" and (not case.repro_test or not case.hidden_test()):
            problems.append(f"{case.case_id}: patch cases need a reproduction and a hidden test")
        if ev["expected_outcome"] == "needs_clarification" and case.repro_test:
            problems.append(f"{case.case_id}: clarification cases must not ship a reproduction test")
        issue_text = json.dumps(case.issue)
        hidden = case.hidden_test() or ""
        for line in hidden.splitlines():
            if line.strip().startswith("assert") and line.strip() in issue_text:
                problems.append(f"{case.case_id}: hidden assertion leaked into issue text")
    return problems
