"""Build the sample git repositories and per-case base commits.

For each fixture repository a git repo is created under <data_dir>/repos/<name>
with one `main` commit containing the clean source. Each benchmark case gets an
orphan commit (no parent, so `git log` reveals nothing) whose tree is `main`
with the case's bug injection applied. Author, committer and dates are fixed so
commit hashes are reproducible on any machine.
"""

from __future__ import annotations

import json
import shutil
import stat
from pathlib import Path
from typing import Dict, List

from ..config import PROJECT_ROOT, Settings, get_settings
from ..utils.gitcmd import git
from .benchmark import BenchmarkCase, load_cases, load_manifest

GIT_ENV = {
    "GIT_AUTHOR_NAME": "RepoPilot Fixtures", "GIT_AUTHOR_EMAIL": "fixtures@repopilot.invalid",
    "GIT_COMMITTER_NAME": "RepoPilot Fixtures", "GIT_COMMITTER_EMAIL": "fixtures@repopilot.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+00:00", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+00:00",
}
SKIP_PARTS = {"__pycache__", ".pytest_cache"}


class InjectionError(ValueError):
    pass


def _rm(func, path, _exc):
    Path(path).chmod(stat.S_IWRITE)
    func(path)


def read_fixture(source: Path) -> Dict[str, bytes]:
    files = {}
    for p in sorted(source.rglob("*")):
        if p.is_file() and not (set(p.relative_to(source).parts) & SKIP_PARTS) and p.suffix != ".pyc":
            files[p.relative_to(source).as_posix()] = p.read_bytes().replace(b"\r\n", b"\n")
    return files


def apply_injection(files: Dict[str, bytes], injection: List[dict]) -> Dict[str, bytes]:
    out = dict(files)
    for inj in injection:
        text = out[inj["path"]].decode("utf-8")
        n = text.count(inj["find"])
        if n != 1:
            raise InjectionError(f"{inj['path']}: injection target found {n} times (need exactly 1)")
        out[inj["path"]] = text.replace(inj["find"], inj["replace"]).encode("utf-8")
    return out


def _commit_tree(repo: Path, files: Dict[str, bytes], message: str, index_name: str) -> str:
    env = {**GIT_ENV, "GIT_INDEX_FILE": str(repo / ".git" / index_name)}
    (repo / ".git" / index_name).unlink(missing_ok=True)
    entries = []
    for path, data in sorted(files.items()):
        sha = git(["hash-object", "-w", "--stdin", "--no-filters"], repo, input_bytes=data).strip()
        entries.append(f"100644 {sha}\t{path}")
    git(["update-index", "--add", "--index-info"], repo, env=env, input_bytes=("\n".join(entries) + "\n").encode())
    tree = git(["write-tree"], repo, env=env).strip()
    (repo / ".git" / index_name).unlink(missing_ok=True)
    return git(["commit-tree", tree, "-m", message], repo, env=env).strip()


def prepare_repository(name: str, source: Path, dest: Path, cases: List[BenchmarkCase]) -> Dict[str, str]:
    if dest.exists():
        shutil.rmtree(dest, onerror=_rm)
    dest.mkdir(parents=True)
    git(["init", "-q", "-b", "main"], dest)
    for key, val in (("core.autocrlf", "false"), ("user.name", "RepoPilot Fixtures"),
                     ("user.email", "fixtures@repopilot.invalid"), ("commit.gpgsign", "false")):
        git(["config", key, val], dest)
    clean = read_fixture(source)
    main = _commit_tree(dest, clean, f"{name}: fixture source", "rp-index")
    git(["update-ref", "refs/heads/main", main], dest)
    git(["checkout", "-q", "-f", "main"], dest)
    commits = {"main": main}
    for case in cases:
        buggy = apply_injection(clean, case.load_eval()["bug_injection"])
        sha = _commit_tree(dest, buggy, f"Snapshot for benchmark case {case.case_id}", "rp-index")
        git(["update-ref", f"refs/heads/case/{case.case_id}", sha], dest)
        commits[case.case_id] = sha
    return commits


def prepare_all(settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    manifest = load_manifest()
    cases = load_cases()
    lock = {"benchmark": manifest["benchmark"], "version": manifest["version"], "repositories": {}, "cases": {}}
    for repo in manifest["repositories"]:
        repo_cases = [c for c in cases if c.repository == repo["name"]]
        commits = prepare_repository(repo["name"], PROJECT_ROOT / repo["source"],
                                     settings.repos_dir / repo["name"], repo_cases)
        lock["repositories"][repo["name"]] = {"main": commits.pop("main")}
        for cid, sha in commits.items():
            lock["cases"][cid] = {"repository": repo["name"], "base_commit": sha}
    (settings.repos_dir / "base_commits.json").write_text(json.dumps(lock, indent=2), encoding="utf-8")
    return lock


def load_lock(settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    path = settings.repos_dir / "base_commits.json"
    if not path.exists():
        raise FileNotFoundError("sample repositories not prepared: run `python scripts/prepare_samples.py`")
    return json.loads(path.read_text(encoding="utf-8"))


def reference_patch(case: BenchmarkCase) -> str:
    """Evaluator-only: the inverse of the bug injection, as a unified diff."""
    from ..patches.unidiff import make_unified_diff

    manifest = load_manifest()
    src = next(r for r in manifest["repositories"] if r["name"] == case.repository)
    clean = read_fixture(PROJECT_ROOT / src["source"])
    inj = case.load_eval()["bug_injection"]
    buggy = apply_injection(clean, inj)
    return "".join(make_unified_diff(p, buggy[p].decode(), clean[p].decode()) for p in sorted({i["path"] for i in inj}))
