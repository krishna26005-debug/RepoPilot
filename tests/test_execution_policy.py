"""Command allow-listing, result classification and the in-container harness checks (no Docker needed)."""

import base64
import importlib.util
import io
import sys
import tarfile

import pytest

from repopilot.config import PROJECT_ROOT
from repopilot.patches import unidiff as unidiff_module
from repopilot.sandbox.docker_runner import DockerSandbox
from repopilot.testing.commands import CommandRejected, TestCommand, validate_command
from repopilot.testing.runner import TestRunner, build_archive, classify

# In the container, harness.py sits next to a copy of unidiff.py; mirror that layout here.
sys.modules.setdefault("unidiff", unidiff_module)
_spec = importlib.util.spec_from_file_location("rp_harness", PROJECT_ROOT / "src/repopilot/sandbox/harness/harness.py")
harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(harness)

FILES = ["pkg/mod.py", "tests/test_mod.py"]


def cmd(*targets, id="t1", timeout=60):
    return TestCommand(id, "regression", list(targets), timeout)


def test_command_argv_shape_is_fixed():
    argv = cmd("tests").argv()
    assert argv[:3] == ["python", "-m", "pytest"] and argv[-1] == "tests"
    assert cmd("tests").display() == "python -m pytest -q tests"


@pytest.mark.parametrize("target", ["tests", "tests/test_mod.py", "tests/test_mod.py::test_a"])
def test_allowed_targets(target):
    validate_command(cmd(target), FILES)


@pytest.mark.parametrize("target", ["--rootdir=/", "-c", "tests; rm -rf /", "../tests", "/etc", "tests/missing.py",
                                    "$(whoami)", "tests && curl x"])
def test_rejected_targets(target):
    with pytest.raises(CommandRejected):
        validate_command(cmd(target), FILES)


def test_rejects_bad_id_empty_targets_and_timeouts():
    with pytest.raises(CommandRejected):
        validate_command(cmd("tests", id="bad id"), FILES)
    with pytest.raises(CommandRejected):
        validate_command(TestCommand("t", "regression", [], 60), FILES)
    with pytest.raises(CommandRejected):
        validate_command(cmd("tests", timeout=10_000), FILES)


def test_injected_trusted_files_are_allowed():
    validate_command(cmd("repopilot_checks/test_repro_issue.py"), FILES, injected=["repopilot_checks/test_repro_issue.py"])


@pytest.mark.parametrize("exit_code,timed_out,tests,expected", [
    (0, False, [{"outcome": "passed"}], "passed"),
    (0, False, [], "no_tests_collected"),
    (5, False, [], "no_tests_collected"),
    (1, False, [{"outcome": "failed"}], "failed"),
    (2, False, [], "error"),
    (None, True, [], "timed_out"),
])
def test_classify(exit_code, timed_out, tests, expected):
    assert classify(exit_code, timed_out, tests) == expected


def test_runner_without_sandbox_never_executes(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "mod.py").write_text("x = 1\n")
    out = TestRunner(None).run(tmp_path, ["pkg/mod.py"], [cmd("pkg")], "before_patch")
    assert out[0].status == "not_run" and "not executed on the host" in out[0].detail


def test_build_archive_contains_only_listed_files(tmp_path):
    (tmp_path / "a.py").write_text("a = 1\n")
    (tmp_path / "secret.env").write_text("TOKEN=x\n")
    data = base64.b64decode(build_archive(tmp_path, ["a.py"]))
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        assert tf.getnames() == ["a.py"]


def test_docker_args_enforce_isolation():
    args = " ".join(DockerSandbox().docker_args("repopilot-x"))
    for flag in ("--network none", "--user 10001:10001", "--read-only", "--cap-drop ALL", "--pids-limit 128",
                 "--memory 512m", "--security-opt no-new-privileges"):
        assert flag in args
    assert "-v " not in args and "--mount" not in args and "docker.sock" not in args and " -e " not in args


# ------------------------------------------------------------------- harness
def test_harness_accepts_only_pytest_argv():
    harness.validate_argv("t1", ["python", "-m", "pytest", "-q", "--junitxml=/tmp/rp-out/t1.xml", "tests"])
    for bad in (["python", "-c", "print(1)"], ["sh", "-c", "id"], ["python", "-m", "pytest", "--rootdir=/", "tests"],
                ["python", "-m", "pytest", "-q"], ["python", "-m", "pytest", "../x"]):
        with pytest.raises(harness.JobError):
            harness.validate_argv("t1", bad)
    with pytest.raises(harness.JobError):
        harness.validate_argv("bad id", ["python", "-m", "pytest", "tests"])


def test_harness_rejects_unsafe_archive_members(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        data = b"x"
        info = tarfile.TarInfo("../escape.py")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    with pytest.raises(harness.JobError):
        harness.extract(base64.b64encode(buf.getvalue()).decode(), str(tmp_path / "out"))
    assert not (tmp_path / "escape.py").exists()
