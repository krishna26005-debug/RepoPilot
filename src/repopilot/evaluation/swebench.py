"""External track: a pinned sample of SWE-bench Lite (real GitHub issues), retrieval only.

What is evaluated: file- and symbol-level localisation by the two retrievers on
real issues in real repositories. What is NOT evaluated: patch generation or
test execution. Those repositories need per-project environments (compiled
extensions, pinned dependencies) that the offline sandbox cannot build, so no
repair numbers are produced for this track.

Data handling:
- The dataset file is downloaded at a pinned Hugging Face revision and checked
  against a SHA-256 in the manifest. Issue text is not committed to this repo.
- Repositories are shallow-fetched at each instance's `base_commit` only, so the
  fix is not in the fetched history. Fetched code is never executed.
- Agent-visible data is the `problem_statement` only (no `hints_text`, no
  tests, no patch), as in the standard SWE-bench setting.
- Gold labels (evaluator-only) are derived from the upstream fix (`patch`):
  the files it edits, and the functions/classes enclosing its changed lines.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from ..config import BENCHMARK_DIR, REPORTS_DIR, Settings, get_settings
from ..indexing.index import RepoIndex
from ..indexing.python_ast import analyze_python
from ..repositories.ingest import inspect_repository
from ..repositories.workspace import WorkspaceManager
from ..retrieval.base import IssueInput
from ..utils.gitcmd import git
from .metrics import aggregate_retrieval, retrieval_case_metrics

MANIFEST = BENCHMARK_DIR / "external" / "swebench_lite" / "manifest.json"
RESULTS_DIR = REPORTS_DIR / "results"
RETRIEVERS = ("keyword_baseline", "repopilot_symbol_aware")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
# Index limits for this track. Real repositories exceed the interactive default
# (2000 files), so it is raised here; the per-file size cap is unchanged.
TRACK_MAX_FILES = 20_000
TRACK_MAX_FILE_BYTES = 200_000


class SweBenchError(ValueError):
    pass


def load_manifest(path: Path = MANIFEST) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def data_dir(settings: Optional[Settings] = None) -> Path:
    env = os.environ.get("REPOPILOT_SWEBENCH_DIR", "").strip()
    return Path(env) if env else (settings or get_settings()).data_dir / "swebench"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


# ---------------------------------------------------------------- dataset
def dataset_url(manifest: dict) -> str:
    ds = manifest["dataset"]
    return f"https://huggingface.co/datasets/{ds['name']}/resolve/{ds['revision']}/{ds['file']}"


def download_dataset(manifest: dict, dest_dir: Path) -> Path:
    """Download the pinned parquet file (if not cached) and verify its SHA-256."""
    ds = manifest["dataset"]
    dest = dest_dir / f"swebench_lite_{ds['revision'][:12]}.parquet"
    if not dest.exists():
        dest_dir.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(dataset_url(manifest), headers={"User-Agent": "repopilot-benchmark"})
        with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310 (fixed https URL)
            data = resp.read()
        if sha256_bytes(data) != ds["sha256"]:
            raise SweBenchError("downloaded dataset does not match the pinned SHA-256")
        dest.write_bytes(data)
    elif sha256_bytes(dest.read_bytes()) != ds["sha256"]:
        raise SweBenchError(f"cached dataset {dest} does not match the pinned SHA-256; delete it and retry")
    return dest


def read_rows(parquet_path: Path) -> Dict[str, dict]:
    import pyarrow.parquet as pq  # installed with streamlit

    return {r["instance_id"]: r for r in pq.read_table(parquet_path).to_pylist()}


def select_instances(rows: Iterable[dict], per_repo: int) -> List[str]:
    """Deterministic stratified sample: per repository, the `per_repo` instances with the
    lowest SHA-256(instance_id). Chosen before any results were seen; independent of difficulty."""
    by_repo: Dict[str, List[str]] = defaultdict(list)
    for r in rows:
        by_repo[r["repo"]].append(r["instance_id"])
    out = []
    for repo in sorted(by_repo):
        out += sorted(by_repo[repo], key=lambda i: sha256_text(i))[:per_repo]
    return out


# ------------------------------------------------------------ gold labels
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def patch_files(patch: str) -> List[str]:
    files = []
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            files.append(line[6:].strip())
    return files


def changed_old_lines(patch: str) -> Dict[str, List[int]]:
    """Per file, the base-file line numbers the patch touches. Removed lines count
    directly; an inserted line counts the base line just before it (an approximation)."""
    out: Dict[str, List[int]] = {}
    cur: Optional[str] = None
    old_no = old_left = new_left = 0
    for line in patch.splitlines():
        if old_left > 0 or new_left > 0:  # inside a hunk: count lines, never parse headers
            tag = line[:1] or " "
            if tag == " ":
                old_no += 1
                old_left -= 1
                new_left -= 1
            elif tag == "-":
                out[cur].append(old_no)
                old_no += 1
                old_left -= 1
            elif tag == "+":
                out[cur].append(max(old_no - 1, 1))  # insertion: attribute to the preceding base line
                new_left -= 1
            continue
        if line.startswith("+++ b/"):
            cur = line[6:].strip()
            out.setdefault(cur, [])
            continue
        m = _HUNK.match(line)
        if m and cur is not None:
            old_no = int(m.group(1))
            old_left = int(m.group(2)) if m.group(2) is not None else 1
            new_left = int(m.group(4)) if m.group(4) is not None else 1
    return {k: sorted(set(v)) for k, v in out.items()}


def enclosing_symbols(path: str, source: str, lines: List[int]) -> List[str]:
    """Innermost function/method/class containing each changed line (module-level edits add none)."""
    syms = analyze_python(path, source).symbols
    found = []
    for ln in lines:
        inner = [s for s in syms if s.start_line <= ln <= s.end_line]
        if inner:
            best = min(inner, key=lambda s: s.end_line - s.start_line)
            if best.qualname not in found:
                found.append(best.qualname)
    return found


# ------------------------------------------------------------------ cases
@dataclass
class SweBenchCase:
    case_id: str
    repo: str
    base_commit: str
    row: dict  # full dataset row; only `problem_statement` is agent-visible

    split = "swebench_lite"

    @property
    def url(self) -> str:
        number = self.case_id.rsplit("-", 1)[-1]
        return f"https://github.com/{self.repo}/pull/{number}"

    def agent_issue(self) -> IssueInput:
        """The only path from this case to a retriever/workflow: problem statement only."""
        text = self.row["problem_statement"].replace("\r\n", "\n").strip()
        title, _, body = text.partition("\n")
        return IssueInput(self.case_id, title.strip()[:300], body.strip())

    # ----- evaluator-only below -------------------------------------------
    @cached_property
    def gold_files(self) -> List[str]:
        return patch_files(self.row["patch"])

    def gold_symbols(self, read_base_file) -> List[str]:
        out: List[str] = []
        for path, lines in changed_old_lines(self.row["patch"]).items():
            if path.endswith(".py"):
                for q in enclosing_symbols(path, read_base_file(path), lines):
                    if q not in out:
                        out.append(q)
        return out


def _valid_repo(repo: str) -> bool:
    return bool(REPO_RE.match(repo)) and not ({".", ".."} & set(repo.split("/")))


def repo_dir(root: Path, repo: str) -> Path:
    if not _valid_repo(repo):
        raise SweBenchError(f"invalid repository name {repo!r}")
    return root / "repos" / repo.replace("/", "__")


def load_cases(settings: Optional[Settings] = None, manifest_path: Path = MANIFEST,
               parquet_path: Optional[Path] = None) -> List[SweBenchCase]:
    manifest = load_manifest(manifest_path)
    parquet_path = parquet_path or download_dataset(manifest, data_dir(settings))
    rows = read_rows(parquet_path)
    cases = []
    for entry in manifest["cases"]:
        row = rows.get(entry["instance_id"])
        if row is None:
            raise SweBenchError(f"{entry['instance_id']} not in the pinned dataset")
        if row["base_commit"] != entry["base_commit"] or row["repo"] != entry["repo"]:
            raise SweBenchError(f"{entry['instance_id']}: dataset row does not match the manifest")
        if sha256_text(row["problem_statement"]) != entry["problem_statement_sha256"]:
            raise SweBenchError(f"{entry['instance_id']}: problem statement changed since the manifest was frozen")
        cases.append(SweBenchCase(entry["instance_id"], row["repo"], row["base_commit"], row))
    return cases


def validate_manifest(manifest_path: Path = MANIFEST) -> List[str]:
    """Offline consistency checks (no download)."""
    problems = []
    m = load_manifest(manifest_path)
    ids = [c["instance_id"] for c in m["cases"]]
    if len(ids) != len(set(ids)):
        problems.append("duplicate instance ids")
    if not SHA_RE.match(m["dataset"]["revision"]) or not re.match(r"^[0-9a-f]{64}$", m["dataset"]["sha256"]):
        problems.append("dataset revision/sha256 malformed")
    for c in m["cases"]:
        if not _valid_repo(c["repo"]):
            problems.append(f"{c['instance_id']}: invalid repo name")
        if not SHA_RE.match(c["base_commit"]):
            problems.append(f"{c['instance_id']}: base_commit is not a full SHA-1")
        if c["repo"].replace("/", "__") != c["instance_id"].rsplit("-", 1)[0]:
            problems.append(f"{c['instance_id']}: repo does not match instance id")
    return problems


# --------------------------------------------------------------- prepare
def prepare(settings: Optional[Settings] = None, progress=print) -> dict:
    """Download the pinned dataset and shallow-fetch every base commit. Code is never executed."""
    root = data_dir(settings)
    cases = load_cases(settings)
    fetched = {}
    for case in cases:
        rdir = repo_dir(root, case.repo)
        if not (rdir / ".git").exists():
            rdir.mkdir(parents=True, exist_ok=True)
            git(["init", "-q"], rdir)
            git(["config", "core.autocrlf", "false"], rdir)
            git(["remote", "add", "origin", f"https://github.com/{case.repo}"], rdir)
        try:
            git(["cat-file", "-e", f"{case.base_commit}^{{commit}}"], rdir)
            status = "cached"
        except Exception:  # noqa: BLE001
            t0 = time.time()
            git(["-c", "protocol.version=2", "fetch", "-q", "--no-tags", "--depth", "1", "origin", case.base_commit],
                rdir, timeout=900)
            status = f"fetched in {time.time() - t0:.1f}s"
        progress(f"[prepare] {case.case_id}: {status}")
        fetched[case.case_id] = status
    return {"data_dir": str(root), "cases": fetched}


# ------------------------------------------------------------- evaluation
def workspace_id(case_id: str) -> str:
    """Alphanumeric-and-dash id accepted by WorkspaceManager (instance ids contain underscores)."""
    slug = re.sub(r"[^a-z0-9]+", "-", case_id.lower()).strip("-")[-40:]
    return f"swe-{slug}-{int(time.time() * 1000) % 10**8}"


def run_retrieval(settings: Optional[Settings] = None, progress=print, only: Optional[List[str]] = None) -> dict:
    from ..service import make_retriever

    settings = settings or get_settings()
    manifest = load_manifest()
    root = data_dir(settings)
    cases = [c for c in load_cases(settings) if not only or c.case_id in only]
    wm = WorkspaceManager(root / "workspaces")
    started = datetime.now(timezone.utc)
    per: Dict[str, List[dict]] = {n: [] for n in RETRIEVERS}
    for case in cases:
        rdir = repo_dir(root, case.repo)
        snap = inspect_repository(rdir, case.base_commit, max_file_bytes=TRACK_MAX_FILE_BYTES, max_files=TRACK_MAX_FILES)
        included = {f.path for f in snap.included}
        ws = wm.create(rdir, snap.base_commit, workspace_id(case.case_id))
        try:
            t0 = time.perf_counter()
            index = RepoIndex.build(ws.path, sorted(included))
            index_s = time.perf_counter() - t0
            gold = case.gold_files
            gold_sym = case.gold_symbols(lambda p: git(["show", f"{case.base_commit}:{p}"], rdir))
            issue = case.agent_issue()
            for name in RETRIEVERS:
                res = make_retriever(name, settings).retrieve(index, issue)
                ranked = [f.path for f in res.files]
                m = retrieval_case_metrics(ranked, gold, [s.qualname for s in res.symbols], gold_sym)
                m.update({"case_id": case.case_id, "split": case.split, "repo": case.repo, "url": case.url,
                          "gold_files": gold, "gold_symbols": gold_sym,
                          "gold_indexed": all(g in index.files for g in gold),
                          "ranked_files_returned": len(ranked), "top_files": res.top_paths(5),
                          "top_symbols": [s.qualname for s in res.symbols[:5]],
                          "context_chars": res.context_chars, "approx_tokens": res.approx_tokens,
                          "retrieval_ms": round(res.seconds * 1000, 3),
                          "files_in_snapshot": len(snap.files), "files_indexed": len(index.files),
                          "python_files_parsed": len(index.modules), "index_s": round(index_s, 2)})
                per[name].append(m)
            r0 = per[RETRIEVERS[0]][-1]
            r1 = per[RETRIEVERS[1]][-1]
            progress(f"[swebench] {case.case_id}: gold rank baseline={r0['first_gold_rank']} "
                     f"repopilot={r1['first_gold_rank']} ({len(index.files)} files, index {index_s:.0f}s)")
        finally:
            wm.cleanup(ws)
    out = {
        "experiment_id": f"swe-{started.strftime('%Y%m%dT%H%M%SZ')}", "started_at": started.isoformat(),
        "track": "swebench_lite_retrieval",
        "benchmark": {"name": manifest["name"], "version": manifest["version"], "dataset": manifest["dataset"],
                      "selection": manifest["selection"], "cases": len(cases)},
        "scope": "Retrieval (fault localisation) only. No patches were generated and no tests were run on this track.",
        "index_limits": {"max_files": TRACK_MAX_FILES, "max_file_bytes": TRACK_MAX_FILE_BYTES},
        "tuning": "None. Retriever weights were frozen on the synthetic development split before this track existed.",
        "model": {"used": False},
        "retrieval": {},
    }
    for name, rows in per.items():
        by_repo = {repo: aggregate_retrieval([r for r in rows if r["repo"] == repo])
                   for repo in sorted({r["repo"] for r in rows})}
        out["retrieval"][name] = {"per_case": rows, "all": aggregate_retrieval(rows), "by_repo": by_repo}
    out["finished_at"] = datetime.now(timezone.utc).isoformat()
    return out


def save(result: dict, directory: Path = RESULTS_DIR) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{result['experiment_id']}.json"
    text = json.dumps(result, indent=2)
    path.write_text(text, encoding="utf-8")
    (directory / "swebench_latest.json").write_text(text, encoding="utf-8")
    return path


def summary_pairs(result: dict) -> List[Tuple[str, str, str]]:
    """(metric, baseline, repopilot) rows for reports."""
    b = result["retrieval"]["keyword_baseline"]["all"]
    p = result["retrieval"]["repopilot_symbol_aware"]["all"]

    def f(v):
        if isinstance(v, dict):
            return f"{v['num']}/{v['den']}" if v else "-"
        return "-" if v is None else str(v)
    keys = [("mrr", "MRR"), ("all_gold_in_top1", "Gold file at rank 1"), ("all_gold_in_top3", "Gold file in top-3"),
            ("all_gold_in_top5", "Gold file in top-5"), ("symbol_hit@5", "Gold symbol in top-5 symbols"),
            ("mean_context_chars", "Mean context (chars)"), ("median_retrieval_ms", "Median retrieval (ms)")]
    return [(label, f(b.get(k)), f(p.get(k))) for k, label in keys]
