#!/usr/bin/env python3
"""RepoPilot sandbox harness. Runs INSIDE the isolated container.

Reads one JSON job from stdin, extracts the workspace archive into tmpfs,
optionally applies candidate patches, runs allow-listed pytest commands and
prints one JSON result between markers on stdout.

Standard library only. The host validates commands too; this file re-validates
them so a compromised host-side component still cannot run arbitrary argv.
"""

import base64
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from unidiff import PatchApplyError, PatchFormatError, apply_file_patch, parse_unified_diff  # noqa: E402

BEGIN, END = "REPOPILOT_RESULT_BEGIN", "REPOPILOT_RESULT_END"
WORK_ROOT = "/tmp/rp"
OUT_DIR = "/tmp/rp-out"
PREFIX = ["python", "-m", "pytest"]
FLAGS = {"-q", "--no-header", "-rN", "-x", "-p", "no:cacheprovider"}
TARGET_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*(::[A-Za-z0-9_\[\]./-]+)*$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
CHILD_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "PYTHONDONTWRITEBYTECODE": "1",
             "PYTHONHASHSEED": "0", "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8"}


class JobError(Exception):
    pass


def validate_argv(cmd_id, argv):
    if not ID_RE.match(cmd_id or ""):
        raise JobError("invalid command id")
    if argv[:3] != PREFIX:
        raise JobError("only `python -m pytest` is allowed")
    junit = "--junitxml=%s/%s.xml" % (OUT_DIR, cmd_id)
    targets = 0
    for arg in argv[3:]:
        if arg in FLAGS or arg == junit:
            continue
        if arg.startswith("-") or ".." in arg or not TARGET_RE.match(arg):
            raise JobError("argument not allowed: %r" % arg[:80])
        targets += 1
    if targets == 0:
        raise JobError("at least one test target is required")


def safe_rel(path):
    if not path or path.startswith("/") or "\\" in path or "\x00" in path:
        raise JobError("unsafe path: %r" % path)
    parts = path.split("/")
    if any(p in ("", "..") for p in parts) or parts[0] == ".git":
        raise JobError("unsafe path: %r" % path)
    return path


def extract(archive_b64, dest):
    data = base64.b64decode(archive_b64)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar.getmembers():
            safe_rel(m.name)
            if not (m.isfile() or m.isdir()):
                raise JobError("archive may contain only regular files and directories")
            if m.size > 5_000_000:
                raise JobError("archive member too large")
        for m in tar.getmembers():
            target = os.path.join(dest, m.name)
            if m.isdir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with tar.extractfile(m) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


def write_files(root, files):
    for rel, content in (files or {}).items():
        target = os.path.join(root, safe_rel(rel))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(content)


def apply_patch(root, diff_text):
    for fp in parse_unified_diff(diff_text):
        rel = safe_rel(fp.path)
        target = os.path.join(root, rel)
        original = None
        if os.path.exists(target):
            with open(target, "r", encoding="utf-8", newline="") as fh:
                original = fh.read()
        new = apply_file_patch(original, fp)
        if new is None:
            os.remove(target)
        else:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="") as fh:
                fh.write(new)


def parse_junit(path):
    if not os.path.exists(path):
        return None
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return None
    tests = []
    for case in root.iter("testcase"):
        outcome, message = "passed", ""
        for tag in ("failure", "error", "skipped"):
            el = case.find(tag)
            if el is not None:
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                message = (el.get("message") or "")[:300]
                break
        tests.append({"name": case.get("name", ""), "classname": case.get("classname", ""),
                      "outcome": outcome, "message": message, "time": float(case.get("time") or 0)})
    return tests


def run_command(cmd, cwd, max_chars):
    cmd_id, argv, timeout = cmd["id"], list(cmd["argv"]), int(cmd.get("timeout_s", 60))
    validate_argv(cmd_id, argv)
    os.makedirs(OUT_DIR, exist_ok=True)
    junit_path = "%s/%s.xml" % (OUT_DIR, cmd_id)
    if os.path.exists(junit_path):
        os.remove(junit_path)
    started = time.time()
    proc = subprocess.Popen(argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=CHILD_ENV,
                            start_new_session=True)
    timed_out = False
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, err = proc.communicate()
    ended = time.time()
    return {
        "id": cmd_id, "argv": argv, "exit_code": proc.returncode, "timed_out": timed_out,
        "started_at": started, "ended_at": ended, "duration_s": round(ended - started, 3),
        "stdout": out.decode("utf-8", "replace")[-max_chars:], "stderr": err.decode("utf-8", "replace")[-max_chars:],
        "tests": parse_junit(junit_path),
    }


def run_single(job, base):
    if job.get("patch"):
        apply_patch(base, job["patch"])
    write_files(base, job.get("extra_files"))
    return {"mode": "single", "commands": [run_command(c, base, job.get("max_output_chars", 20000))
                                           for c in job["commands"]]}


def run_search(job, base):
    deadline = time.time() + int(job.get("budget_s", 240))
    results = []
    for cand in job["candidates"]:
        if time.time() > deadline:
            results.append({"id": cand["id"], "skipped": "search budget exhausted"})
            continue
        work = os.path.join(WORK_ROOT, "cand")
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(base, work)
        entry = {"id": cand["id"], "applied": False, "passed": False, "commands": []}
        try:
            apply_patch(work, cand["diff"])
            entry["applied"] = True
        except (PatchFormatError, PatchApplyError, JobError) as exc:
            entry["error"] = str(exc)[:300]
            results.append(entry)
            continue
        write_files(work, job.get("extra_files"))
        passed = True
        for cmd in job["commands"]:
            r = run_command(cmd, work, 1500)
            entry["commands"].append(r)
            if r["timed_out"] or r["exit_code"] != 0:
                passed = False
                break
        entry["passed"] = passed
        results.append(entry)
        if passed and job.get("stop_on_first_pass", True):
            break
    return {"mode": "search", "candidates": results}


def main():
    try:
        job = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        shutil.rmtree(WORK_ROOT, ignore_errors=True)
        base = os.path.join(WORK_ROOT, "base")
        os.makedirs(base)
        extract(job["archive_b64"], base)
        result = run_search(job, base) if job.get("candidates") is not None else run_single(job, base)
        result["ok"] = True
    except (JobError, PatchFormatError, PatchApplyError, KeyError, ValueError) as exc:
        result = {"ok": False, "error": "%s: %s" % (type(exc).__name__, str(exc)[:500])}
    result["python"] = sys.version.split()[0]
    result["uid"] = os.getuid()
    sys.stdout.write("\n%s\n%s\n%s\n" % (BEGIN, json.dumps(result), END))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
