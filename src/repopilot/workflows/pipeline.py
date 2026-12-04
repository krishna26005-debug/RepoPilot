"""The RepoPilot run workflow.

Issue -> ingest -> isolated workspace -> index -> retrieve -> plan ->
reproduce (sandbox) -> patch strategy -> validate -> apply (workspace) ->
tests after patch (sandbox) -> [limited revision] -> human review.

Deterministic components: ingestion, indexing, retrieval, planning template,
validation, test execution, template search repair.
Model-backed components (only with a configured provider): the LLM agent's
investigation and patch proposal.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from ..agents.base import PatchContext, PatchProposal
from ..config import Settings, get_settings
from ..indexing.index import RepoIndex
from ..patches.policy import PatchPolicy, apply_validated_patch, validate_patch
from ..repositories.ingest import inspect_repository
from ..repositories.registry import resolve_repository
from ..repositories.workspace import Workspace, WorkspaceManager
from ..retrieval.base import IssueInput
from ..testing.commands import CommandRejected, TestCommand, validate_command
from ..testing.runner import TestResult, TestRunner
from ..tracing.trace import TraceRecorder, utcnow
from .state import ALLOWED, RunStatus, check_transition

RECORD_SCHEMA_VERSION = 1
S = RunStatus

STANDARD_LIMITATIONS = [
    "Passing the reproduction and regression tests is evidence about those tests only; it does not prove the patch is correct.",
    "A git worktree isolates files, not execution. Tests ran in a Docker container with network disabled; container isolation is not a guarantee against every attack.",
    "Nothing is merged or pushed. Review decisions are recorded locally only.",
]


@dataclass
class RunSpec:
    repository: str
    base_commit: Optional[str]
    issue: IssueInput
    regression: TestCommand
    reproduction: Optional[TestCommand] = None
    extra_files: Dict[str, str] = field(default_factory=dict)  # trusted check files (repro test)
    case_id: Optional[str] = None
    source: str = "benchmark"  # benchmark | local


def spec_from_case(case, base_commit: str) -> RunSpec:
    return RunSpec(case.repository, base_commit, case.agent_issue(), case.regression_command(),
                   case.reproduction_command(), case.repro_files(), case.case_id, "benchmark")


@dataclass
class RunArtifacts:
    record: dict
    workspace: Optional[Workspace]
    files: List[str]


class Pipeline:
    def __init__(self, runner: TestRunner, settings: Optional[Settings] = None, policy: Optional[PatchPolicy] = None):
        self.settings = settings or get_settings()
        self.runner = runner
        lim = self.settings.limits
        self.policy = policy or PatchPolicy(max_files=lim.max_patch_files, max_changed_lines=lim.max_patch_changed_lines,
                                            max_bytes=lim.max_patch_bytes)
        self.workspaces = WorkspaceManager(self.settings.workspaces_dir)

    def run(self, spec: RunSpec, strategy, retriever, keep_workspace: bool = False) -> RunArtifacts:
        run_id = f"run-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
        trace = TraceRecorder(run_id)
        t_start = time.perf_counter()
        state = S.CREATED
        rec: dict = {
            "schema_version": RECORD_SCHEMA_VERSION, "run_id": run_id, "created_at": utcnow(), "finished_at": None,
            "execution_mode": "live_model" if strategy.uses_model else "offline_deterministic",
            "recorded": False, "case_id": spec.case_id, "source": spec.source, "issue": spec.issue.to_dict(),
            "strategy": strategy.describe(), "retriever": retriever.name, "status": state.value,
            "status_history": [{"status": state.value, "at": utcnow()}], "outcome": None, "outcome_detail": "",
            "repository": {}, "workspace": {}, "index": {}, "retrieval": {}, "plan": {}, "reproduction": [],
            "proposal": {}, "patch": {"attempts": []}, "tests_after": [], "review": {"status": "not_requested",
                                                                                      "history": []},
            "sandbox": self.runner.sandbox.isolation_summary() if self.runner.sandbox else {"runtime": "none"},
            "usage": {}, "timings": {}, "limitations": list(STANDARD_LIMITATIONS), "trace": [],
        }

        def move(new: RunStatus, detail: str = ""):
            nonlocal state
            state = check_transition(state, new)
            rec["status"] = state.value
            rec["status_history"].append({"status": state.value, "at": utcnow(), "detail": detail})
            trace.event("workflow", "state_change", status=state.value, detail=detail)

        ws: Optional[Workspace] = None
        files: List[str] = []
        trace.event("workflow", "run_started", run_id=run_id, case_id=spec.case_id, strategy=strategy.name,
                    retriever=retriever.name, execution_mode=rec["execution_mode"])
        try:
            # ---------------------------------------------------------- prepare
            move(S.PREPARING)
            with trace.step("ingest") as st:
                repo = resolve_repository(spec.repository, self.settings)
                snap = inspect_repository(repo.path, spec.base_commit, self.settings.limits.max_file_bytes,
                                          self.settings.limits.max_index_files, name=repo.name)
                files = [f.path for f in snap.included]
                rec["repository"] = {"name": repo.name, "kind": repo.kind, "base_commit": snap.base_commit,
                                     "files_total": len(snap.files), "files_included": len(snap.included),
                                     "files_excluded": len(snap.excluded),
                                     "excluded_examples": [{"path": f.path, "reason": f.reason} for f in snap.excluded[:20]]}
                st["summary"] = {"base_commit": snap.base_commit, "files_included": len(files)}
            with trace.step("create_workspace") as st:
                ws = self.workspaces.create(repo.path, snap.base_commit, run_id)
                rec["workspace"] = {**ws.to_dict(), "isolation": "git worktree (file isolation only)"}
                st["summary"] = {"workspace": ws.path.name}
            commands = [c for c in (spec.reproduction, spec.regression) if c]
            for c in commands:
                validate_command(c, files, injected=spec.extra_files.keys())

            # --------------------------------------------------------- retrieve
            move(S.RETRIEVING)
            with trace.step("index") as st:
                index = RepoIndex.build(ws.path, files)
                rec["index"] = index.stats()
                st["summary"] = {k: rec["index"][k] for k in ("files_indexed", "symbols", "test_links")}
            with trace.step("retrieve", retriever=retriever.name) as st:
                retrieval = retriever.retrieve(index, spec.issue)
                rd = retrieval.to_dict()
                rd["files"] = rd["files"][:10]
                rd["symbols"] = rd["symbols"][:15]
                rec["retrieval"] = rd
                st["summary"] = {"top_files": retrieval.top_paths(3), "context_chars": retrieval.context_chars,
                                 "seconds": round(retrieval.seconds, 4)}

            # ------------------------------------------------------------- plan
            move(S.PLANNING)
            rec["plan"] = self._plan(spec, retrieval, strategy)
            trace.event("planning", "plan", **rec["plan"])

            ctx = PatchContext(spec.issue, index, retrieval, ws.path, files, self.runner,
                               [c for c in (spec.reproduction, spec.regression) if c], spec.extra_files, None,
                               self.settings.limits, self.policy, trace)

            # -------------------------------------------------------- reproduce
            if spec.reproduction:
                move(S.REPRODUCING)
                with trace.step("reproduce") as st:
                    before = self.runner.run(ws.path, files, [spec.reproduction], "before_patch", spec.extra_files)
                    rec["reproduction"] = [r.to_dict() for r in before]
                    st["summary"] = {"status": before[0].status, "exit_code": before[0].exit_code}
                r0 = before[0]
                if r0.status == "passed":
                    move(S.COULD_NOT_REPRODUCE, "reproduction test passes before any change")
                    return self._finish(rec, trace, t_start, "could_not_reproduce",
                                        "The reproduction test already passes on the base commit.", ws, files, keep_workspace)
                if r0.status != "failed":
                    move(S.FAILED, f"reproduction could not run: {r0.status}")
                    return self._finish(rec, trace, t_start, "environment_error",
                                        f"Reproduction test status: {r0.status}. {r0.detail}", ws, files, keep_workspace)
                ctx.reproduced = True

            # ----------------------------------------------- patch / validate / test
            move(S.PATCHING)
            with trace.step("propose_patch", strategy=strategy.name) as st:
                proposal = strategy.propose(ctx)
                st["summary"] = {"status": proposal.status}
            attempt = 0
            while True:
                attempt += 1
                rec["proposal"] = self._proposal_dict(proposal)
                if proposal.usage:
                    rec["usage"] = proposal.usage
                if proposal.status == "needs_clarification":
                    move(S.NEEDS_CLARIFICATION, proposal.question[:200])
                    return self._finish(rec, trace, t_start, "needs_clarification", proposal.question, ws, files, keep_workspace)
                if proposal.status == "no_patch":
                    move(S.NO_PATCH, proposal.rationale[:200])
                    return self._finish(rec, trace, t_start, "no_patch_found", proposal.rationale, ws, files, keep_workspace)
                if proposal.status != "proposed":
                    move(S.FAILED, proposal.rationale[:200])
                    return self._finish(rec, trace, t_start, "error", proposal.rationale, ws, files, keep_workspace)

                move(S.VALIDATING)
                with trace.step("validate_patch") as st:
                    validation = validate_patch(proposal.diff, ws.path, self.policy)
                    st["summary"] = validation.to_dict()
                att = {"attempt": attempt, "diff": proposal.diff, "validation": validation.to_dict(), "tests": []}
                rec["patch"]["attempts"].append(att)
                if not validation.ok:
                    feedback = "Patch rejected by validation:\n" + "\n".join(validation.errors)
                    revised = self._maybe_revise(strategy, ctx, proposal, feedback, attempt, trace)
                    if revised:
                        move(S.PATCHING, "revision after validation failure")
                        proposal = revised
                        continue
                    move(S.NO_PATCH, "patch failed validation")
                    return self._finish(rec, trace, t_start, "patch_invalid", feedback, ws, files, keep_workspace)

                with trace.step("apply_patch") as st:
                    written = apply_validated_patch(validation, ws.path)
                    diff = self.workspaces.diff(ws)
                    st["summary"] = {"files": written}
                rec["patch"].update({"diff": diff, "files": validation.files, "added": validation.added,
                                     "removed": validation.removed, "validation": validation.to_dict(),
                                     "base_commit": ws.base_commit})

                move(S.TESTING)
                with trace.step("run_tests_after_patch") as st:
                    after = self.runner.run(ws.path, files, commands, "after_patch", spec.extra_files)
                    st["summary"] = {r.command_id: r.status for r in after}
                rec["tests_after"] = [r.to_dict() for r in after]
                att["tests"] = [{"id": r.command_id, "status": r.status} for r in after]
                if all(r.status == "passed" for r in after):
                    move(S.AWAITING_REVIEW, "all allow-listed tests passed in the sandbox")
                    rec["review"]["status"] = "pending"
                    return self._finish(rec, trace, t_start, "patch_ready_for_review",
                                        "Patch applied in the isolated workspace; reproduction and regression tests "
                                        "passed in the sandbox. Awaiting human review.", ws, files, keep_workspace)
                feedback = self._test_feedback(after)
                revised = self._maybe_revise(strategy, ctx, proposal, feedback, attempt, trace)
                if revised:
                    self.workspaces.reset(ws)
                    move(S.PATCHING, "revision after test failure")
                    proposal = revised
                    continue
                move(S.NO_PATCH, "tests failed after patch")
                return self._finish(rec, trace, t_start, "patch_failed_tests", feedback, ws, files, keep_workspace)
        except CommandRejected as exc:
            trace.event("workflow", "error", error_type="CommandRejected", message=str(exc))
            move(S.FAILED, "test command rejected")
            return self._finish(rec, trace, t_start, "error", f"Test command rejected: {exc}", ws, files, keep_workspace)
        except Exception as exc:  # noqa: BLE001 - every failure is recorded, never swallowed silently
            trace.event("workflow", "error", error_type=type(exc).__name__, message=str(exc)[:500])
            if S.FAILED in ALLOWED[state]:
                move(S.FAILED, type(exc).__name__)
            return self._finish(rec, trace, t_start, "error", f"{type(exc).__name__}: {str(exc)[:300]}", ws, files,
                                keep_workspace)

    # ----------------------------------------------------------------- helpers
    def _maybe_revise(self, strategy, ctx, proposal, feedback, attempt, trace) -> Optional[PatchProposal]:
        if attempt > self.settings.limits.max_revisions:
            return None
        revised = strategy.revise(ctx, proposal, feedback)
        if revised is not None:
            trace.event("patching", "revision", attempt=attempt + 1, status=revised.status)
        return revised

    @staticmethod
    def _test_feedback(results: List[TestResult]) -> str:
        lines = []
        for r in results:
            lines.append(f"{r.command_id}: {r.status} (exit {r.exit_code})")
            failed = [t for t in r.tests if t["outcome"] in ("failed", "error")]
            for t in failed[:5]:
                lines.append(f"  - {t['classname']}::{t['name']}: {t['message'][:200]}")
            if not failed and r.stdout:
                lines.append("  " + r.stdout[-800:])
        return "\n".join(lines)

    @staticmethod
    def _proposal_dict(p: PatchProposal) -> dict:
        d = p.to_dict()
        d.pop("diff", None)
        return d

    @staticmethod
    def _plan(spec: RunSpec, retrieval, strategy) -> dict:
        top = retrieval.files[:3]
        steps = []
        if spec.reproduction:
            steps.append(f"Reproduce the issue in the sandbox with `{spec.reproduction.display()}` (must fail first).")
        else:
            steps.append("No reproduction test supplied: the fix cannot be validated against a failing test.")
        steps.append("Investigate the top-ranked files: " + ", ".join(f"`{f.path}`" for f in top) + ".")
        steps.append(f"Generate a candidate patch with: {strategy.label}.")
        steps.append("Validate the patch: format, paths inside the workspace, protected files, size limits.")
        steps.append(f"Apply it in the isolated worktree and run the reproduction test plus `{spec.regression.display()}` in the sandbox.")
        steps.append("Stop for human review. Nothing is merged or pushed.")
        hypotheses = [{"symbol": s.qualname, "path": s.path, "lines": f"{s.start_line}-{s.end_line}",
                       "why": "; ".join(s.reasons[:3])} for s in retrieval.symbols[:3]]
        return {"generated_by": "deterministic template (no model)", "steps": steps, "hypotheses": hypotheses}

    def _finish(self, rec, trace, t_start, outcome, detail, ws, files, keep) -> RunArtifacts:
        rec["outcome"] = outcome
        rec["outcome_detail"] = detail
        rec["finished_at"] = utcnow()
        rec["timings"] = {"total_s": round(time.perf_counter() - t_start, 3),
                          "steps_s": {k: round(v, 3) for k, v in trace.step_timings.items()}}
        if ws is not None and not keep:
            self.workspaces.cleanup(ws)
            rec["workspace"]["state"] = "removed"
            trace.event("workflow", "workspace_removed", workspace=ws.path.name)
        trace.event("workflow", "run_finished", outcome=outcome, status=rec["status"],
                    total_s=rec["timings"]["total_s"])
        rec["trace"] = trace.to_list()
        return RunArtifacts(rec, ws if keep else None, files)
