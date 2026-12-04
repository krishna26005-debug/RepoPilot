"""Benchmark experiments: retrieval comparison, repair comparison, oracle sanity check.

Hidden validation tests are run only here, by the evaluator, after a run has
finished and only on the workspace the run left behind. They are never part of
the run's context.
"""

from __future__ import annotations

import json
import platform
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from ..config import REPORTS_DIR, Settings, get_settings
from ..indexing.index import RepoIndex
from ..repositories.ingest import inspect_repository
from ..repositories.workspace import WorkspaceManager
from ..service import make_pipeline, make_retriever, make_strategy
from ..workflows.pipeline import spec_from_case
from .benchmark import BenchmarkCase, load_cases, load_manifest
from .metrics import aggregate_repair, aggregate_retrieval, retrieval_case_metrics
from .oracle import ReferenceOracle
from .prepare import load_lock

RESULTS_DIR = REPORTS_DIR / "results"
CONFIGS = {
    "baseline": {"retriever": "keyword_baseline", "strategy": "template_search",
                 "label": "Baseline: keyword file retrieval + template search repair"},
    "repopilot": {"retriever": "repopilot_symbol_aware", "strategy": "template_search",
                  "label": "RepoPilot: symbol-aware retrieval + template search repair"},
}


def _env_info(settings: Settings) -> dict:
    def cmd(args):
        try:
            return subprocess.run(args, capture_output=True, timeout=15).stdout.decode().strip()
        except Exception:  # noqa: BLE001
            return None
    return {"python": platform.python_version(), "platform": platform.platform(),
            "docker_server": cmd(["docker", "info", "--format", "{{.ServerVersion}}"]),
            "sandbox_image": settings.sandbox.image,
            "sandbox_image_id": cmd(["docker", "image", "inspect", settings.sandbox.image, "--format", "{{.Id}}"])}


# ------------------------------------------------------------------ retrieval
def run_retrieval_eval(cases: List[BenchmarkCase], settings: Settings) -> dict:
    lock = load_lock(settings)
    wm = WorkspaceManager(settings.workspaces_dir)
    per_case: Dict[str, List[dict]] = {name: [] for name in ("keyword_baseline", "repopilot_symbol_aware")}
    for case in cases:
        ev = case.load_eval()
        repo = settings.repos_dir / case.repository
        snap = inspect_repository(repo, lock["cases"][case.case_id]["base_commit"])
        ws = wm.create(repo, snap.base_commit, f"reval-{case.case_id.lower()}-{int(time.time() * 1000) % 10**8}")
        try:
            index = RepoIndex.build(ws.path, [f.path for f in snap.included])
            issue = case.agent_issue()
            for name in per_case:
                res = make_retriever(name, settings).retrieve(index, issue)
                m = retrieval_case_metrics([f.path for f in res.files], ev["relevant_files"],
                                           [s.qualname for s in res.symbols], ev["relevant_symbols"])
                m.update({"case_id": case.case_id, "split": case.split, "top_files": res.top_paths(5),
                          "context_chars": res.context_chars, "approx_tokens": res.approx_tokens,
                          "retrieval_ms": round(res.seconds * 1000, 3), "gold_files": ev["relevant_files"]})
                per_case[name].append(m)
        finally:
            wm.cleanup(ws)
    out = {}
    for name, rows in per_case.items():
        out[name] = {"per_case": rows, "by_split": {
            split: aggregate_retrieval([r for r in rows if r["split"] == split]) for split in ("development", "test")},
            "all": aggregate_retrieval(rows)}
    return out


# --------------------------------------------------------------------- repair
def _categorize(expected: str, rec: dict, hidden: Optional[str], gold_in_topk: bool) -> str:
    outcome = rec["outcome"]
    if expected == "needs_clarification":
        if outcome == "needs_clarification":
            return "correct_clarification"
        if outcome == "patch_ready_for_review":
            return "unwarranted_patch"
        return outcome
    if outcome == "patch_ready_for_review":
        return "passed_hidden_validation" if hidden == "passed" else "overfit_to_reproduction"
    if outcome == "no_patch_found":
        return "no_candidate_passed" if gold_in_topk else "relevant_file_not_retrieved"
    return outcome  # patch_invalid, patch_failed_tests, needs_clarification, environment_error, error, could_not_reproduce


def run_case_eval(case: BenchmarkCase, strategy, retriever_name: str, settings: Settings, pipeline=None) -> dict:
    pipeline = pipeline or make_pipeline(settings)
    lock = load_lock(settings)
    ev = case.load_eval()
    spec = spec_from_case(case, lock["cases"][case.case_id]["base_commit"])
    art = pipeline.run(spec, strategy, make_retriever(retriever_name, settings), keep_workspace=True)
    rec = art.record
    hidden_status, hidden_result = None, None
    try:
        if art.workspace is not None and rec["outcome"] == "patch_ready_for_review" and case.hidden_command():
            res = pipeline.runner.run(art.workspace.path, art.files, [case.hidden_command()], "evaluation",
                                      case.hidden_files())
            hidden_result = res[0].to_dict()
            hidden_status = res[0].status
    finally:
        if art.workspace is not None:
            pipeline.workspaces.cleanup(art.workspace)
    top_k = getattr(strategy, "top_k_files", 3)
    top_paths = [f["path"] for f in rec["retrieval"].get("files", [])][:top_k]
    gold_in_topk = all(g in top_paths for g in ev["relevant_files"])
    after = {t["command_id"]: t["status"] for t in rec["tests_after"]}
    attempts = rec["patch"]["attempts"]
    return {
        "case_id": case.case_id, "split": case.split, "category_label": ev["category"],
        "expected_outcome": ev["expected_outcome"], "run_id": rec["run_id"], "outcome": rec["outcome"],
        "status": rec["status"], "patch_generated": bool(attempts),
        "patch_applied": bool(attempts) and attempts[-1]["validation"]["ok"],
        "repro_after": after.get("reproduction"), "regression_after": after.get("regression"),
        "hidden": hidden_status, "hidden_counts": hidden_result["counts"] if hidden_result else None,
        "gold_files": ev["relevant_files"], "top_k_files_used": top_paths, "gold_in_top_k": gold_in_topk,
        "category": _categorize(ev["expected_outcome"], rec, hidden_status, gold_in_topk),
        "candidates_generated": rec["proposal"].get("metadata", {}).get("candidates_generated"),
        "candidates_evaluated": rec["proposal"].get("metadata", {}).get("candidates_evaluated"),
        "chosen": rec["proposal"].get("metadata", {}).get("chosen"),
        "diff": rec["patch"].get("diff", ""), "runtime_s": rec["timings"]["total_s"],
        "hidden_result": hidden_result, "record": rec,
    }


def run_oracle_check(cases: List[BenchmarkCase], settings: Settings) -> dict:
    pipeline = make_pipeline(settings)
    rows = []
    lock = load_lock(settings)
    wm = pipeline.workspaces
    for case in cases:
        r = run_case_eval(case, ReferenceOracle(case), "repopilot_symbol_aware", settings, pipeline)
        base_hidden = None
        if case.hidden_command():  # hidden tests must detect the bug on the unpatched base
            repo = settings.repos_dir / case.repository
            snap = inspect_repository(repo, lock["cases"][case.case_id]["base_commit"])
            ws = wm.create(repo, snap.base_commit, f"oracle-{case.case_id.lower()}-{int(time.time() * 1000) % 10**8}")
            try:
                base_hidden = pipeline.runner.run(ws.path, [f.path for f in snap.included], [case.hidden_command()],
                                                  "evaluation", case.hidden_files())[0].status
            finally:
                wm.cleanup(ws)
        rows.append({"case_id": case.case_id, "expected_outcome": r["expected_outcome"], "outcome": r["outcome"],
                     "repro_before": (r["record"]["reproduction"] or [{}])[0].get("status"),
                     "repro_after": r["repro_after"], "regression_after": r["regression_after"],
                     "hidden_after": r["hidden"], "hidden_on_buggy_base": base_hidden,
                     "ok": (r["category"] == "correct_clarification") or (
                         r["hidden"] == "passed" and base_hidden == "failed")})
    return {"cases": rows, "all_ok": all(r["ok"] for r in rows), "ok_count": sum(r["ok"] for r in rows)}


def run_experiment(splits=("development", "test"), configs=("baseline", "repopilot"), with_oracle: bool = True,
                   settings: Optional[Settings] = None, progress=print) -> dict:
    settings = settings or get_settings()
    manifest = load_manifest()
    cases = [c for c in load_cases() if c.split in splits]
    started = datetime.now(timezone.utc)
    result = {
        "experiment_id": f"exp-{started.strftime('%Y%m%dT%H%M%SZ')}", "started_at": started.isoformat(),
        "benchmark": {k: manifest[k] for k in ("benchmark", "version", "frozen_on", "description", "provenance")},
        "splits": {s: [c.case_id for c in cases if c.split == s] for s in splits},
        "environment": _env_info(settings), "configs": {k: CONFIGS[k] for k in configs},
        "model": {"used": False, "note": "No model provider was configured; all patches come from the deterministic "
                                          "template search repair. No LLM results are included."},
    }
    progress(f"[retrieval] evaluating {len(cases)} cases")
    result["retrieval"] = run_retrieval_eval(cases, settings)
    if with_oracle:
        progress("[oracle] reference-fix sanity check")
        result["oracle_check"] = run_oracle_check(cases, settings)
    pipeline = make_pipeline(settings)
    result["repair"] = {}
    for cfg_name in configs:
        cfg = CONFIGS[cfg_name]
        rows = []
        for case in cases:
            r = run_case_eval(case, make_strategy(cfg["strategy"], settings), cfg["retriever"], settings, pipeline)
            progress(f"[{cfg_name}] {case.case_id}: {r['category']} ({r['runtime_s']}s)")
            rows.append(r)
        result["repair"][cfg_name] = {
            "per_case": rows,
            "by_split": {s: aggregate_repair([r for r in rows if r["split"] == s]) for s in splits},
        }
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    return result


def save_experiment(result: dict, directory: Path = RESULTS_DIR) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    slim = json.loads(json.dumps(result))
    for cfg in slim.get("repair", {}).values():
        for row in cfg["per_case"]:
            row.pop("record", None)
    path = directory / f"{result['experiment_id']}.json"
    path.write_text(json.dumps(slim, indent=2), encoding="utf-8")
    (directory / "latest.json").write_text(json.dumps(slim, indent=2), encoding="utf-8")
    return path
