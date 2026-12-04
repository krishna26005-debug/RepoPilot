"""Real sandbox tests: every test here starts Docker containers. Skipped when Docker or the image is missing."""

import pytest

from repopilot.config import Limits
from repopilot.patches.unidiff import make_unified_diff
from repopilot.service import run_case
from repopilot.storage.db import RunStore
from repopilot.testing.commands import TestCommand
from repopilot.testing.runner import TestRunner

pytestmark = pytest.mark.docker

CHECKS = '''
import os, socket, pathlib

def test_runs_as_unprivileged_user():
    assert os.getuid() == 10001 and os.getuid() != 0

def test_network_is_disabled():
    try:
        socket.create_connection(("1.1.1.1", 53), timeout=3)
    except OSError:
        return
    raise AssertionError("network reachable from the sandbox")

def test_no_host_secrets_or_docker_socket():
    assert "REPOPILOT_FAKE_SECRET_TOKEN" not in os.environ
    assert not any("TOKEN" in k or "KEY" in k for k in os.environ)
    assert not pathlib.Path("/var/run/docker.sock").exists()

def test_root_filesystem_is_read_only():
    try:
        pathlib.Path("/usr/rp_write_probe").write_text("x")
    except OSError:
        return
    raise AssertionError("root filesystem is writable")
'''


def workspace(tmp_path, files):
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, newline="")
    return tmp_path, list(files)


def run1(sb, tmp_path, files, target, timeout=30):
    root, paths = workspace(tmp_path, files)
    return TestRunner(sb, Limits()).run(root, paths, [TestCommand("t1", "regression", [target], timeout)], "before_patch")[0]


def test_passing_and_failing_tests(docker_sandbox, tmp_path):
    r = run1(docker_sandbox, tmp_path, {"tests/test_a.py": "def test_ok():\n    assert 1 == 1\n\ndef test_bad():\n    assert 1 == 2\n"},
             "tests")
    assert r.status == "failed" and r.counts["passed"] == 1 and r.counts["failed"] == 1
    assert r.environment["uid"] == 10001 and r.environment["network"] == "none"


def test_pass(docker_sandbox, tmp_path):
    r = run1(docker_sandbox, tmp_path, {"tests/test_a.py": "def test_ok():\n    assert True\n"}, "tests")
    assert r.status == "passed" and r.exit_code == 0


def test_no_tests_collected(docker_sandbox, tmp_path):
    r = run1(docker_sandbox, tmp_path, {"tests/test_a.py": "x = 1\n"}, "tests")
    assert r.status == "no_tests_collected"


def test_timeout_kills_the_test(docker_sandbox, tmp_path):
    r = run1(docker_sandbox, tmp_path, {"tests/test_a.py": "import time\n\ndef test_slow():\n    time.sleep(60)\n"},
             "tests", timeout=3)
    assert r.status == "timed_out" and r.duration_s < 30


def test_isolation_properties(docker_sandbox, tmp_path, monkeypatch):
    monkeypatch.setenv("REPOPILOT_FAKE_SECRET_TOKEN", "host-secret-value-123")
    r = run1(docker_sandbox, tmp_path, {"tests/test_checks.py": CHECKS}, "tests")
    assert r.status == "passed", r.stdout
    assert r.counts["passed"] == 4


def test_output_is_redacted(docker_sandbox, tmp_path):
    r = run1(docker_sandbox, tmp_path, {"tests/test_a.py": "def test_leak():\n    print('api_key=sk-ant-api03-abcdefghijklmnop')\n    assert False\n"},
             "tests")
    assert "sk-ant-api03-abcdefghijklmnop" not in r.stdout


def test_candidate_search_stops_at_first_pass(docker_sandbox, tmp_path):
    src = "def is_adult(age):\n    return age > 18\n"
    root, paths = workspace(tmp_path, {"calc/__init__.py": "", "calc/ops.py": src,
                                       "tests/test_ops.py": "from calc.ops import is_adult\n\ndef test_18():\n    assert is_adult(18)\n"})
    wrong = make_unified_diff("calc/ops.py", src, src.replace("> 18", "> 17 + 2"))
    right = make_unified_diff("calc/ops.py", src, src.replace("> 18", ">= 18"))
    cands = [{"id": "c1", "diff": wrong}, {"id": "c2", "diff": right}, {"id": "c3", "diff": wrong}]
    out = TestRunner(docker_sandbox).search(root, paths, cands, [TestCommand("t1", "regression", ["tests"], 30)])
    assert out.ok and out.first_passing == "c2"
    assert [c["id"] for c in out.candidates] == ["c1", "c2"]


# ---------------------------------------------------------------- end to end
def test_end_to_end_patch_ready_for_review(docker_sandbox, prepared, tmp_path):
    settings, _ = prepared
    store = RunStore(tmp_path / "e2e.sqlite3")
    rec = run_case("IK-004", settings=settings, store=store)
    assert rec["outcome"] == "patch_ready_for_review" and rec["status"] == "awaiting_review"
    assert rec["reproduction"][0]["status"] == "failed"
    assert {t["status"] for t in rec["tests_after"]} == {"passed"}
    assert "+    return today > due" in rec["patch"]["diff"]
    assert store.get(rec["run_id"])["outcome"] == "patch_ready_for_review"
    reviewed = store.add_review(rec["run_id"], "accept", "tester")
    assert reviewed["status"] == "accepted"


def test_end_to_end_clarification(docker_sandbox, prepared, tmp_path):
    settings, _ = prepared
    rec = run_case("TB-005", settings=settings, store=RunStore(tmp_path / "e2e.sqlite3"))
    assert rec["outcome"] == "needs_clarification" and rec["patch"]["attempts"] == []
