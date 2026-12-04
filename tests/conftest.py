"""Shared fixtures.

Tests never call a paid model API. Tests marked `docker` need a running Docker
daemon and the `repopilot-sandbox:1` image; they are skipped otherwise.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional

import pytest

from repopilot.config import Settings
from repopilot.testing.runner import TestResult

GIT_ENV = {"GIT_AUTHOR_NAME": "RepoPilot Tests", "GIT_AUTHOR_EMAIL": "tests@example.invalid",
           "GIT_COMMITTER_NAME": "RepoPilot Tests", "GIT_COMMITTER_EMAIL": "tests@example.invalid"}


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    for k in ("REPOPILOT_MODE", "REPOPILOT_PROVIDER", "REPOPILOT_API_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)


def make_git_repo(root: Path, files: Dict[str, str]) -> str:
    """Create a git repository with one commit; returns the commit sha."""
    root.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, **GIT_ENV}
    run = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, env=env)  # noqa: E731
    run("init", "-q")
    run("config", "core.autocrlf", "false")
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
    run("add", "-A")
    run("commit", "-q", "-m", "init")
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True,
                          env=env).stdout.decode().strip()


TINY_FILES = {
    "calc/__init__.py": "",
    "calc/ops.py": (
        "def add(a, b):\n"
        "    return a + b\n"
        "\n"
        "\n"
        "def is_adult(age):\n"
        "    \"\"\"Adults are 18 or older.\"\"\"\n"
        "    return age > 18\n"
    ),
    "calc/report.py": "from calc.ops import add\n\n\ndef total(xs):\n    out = 0\n    for x in xs:\n        out = add(out, x)\n    return out\n",
    "tests/test_ops.py": "from calc.ops import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n",
    "README.md": "tiny\n",
    ".env": "SECRET_TOKEN=abc\n",
    "data.bin": "\x00\x01",
}


@pytest.fixture
def tiny_repo(tmp_path) -> tuple:
    root = tmp_path / "tiny"
    sha = make_git_repo(root, TINY_FILES)
    return root, sha


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(mode="local", data_dir=tmp_path / "data")


@pytest.fixture(scope="session")
def prepared(tmp_path_factory):
    """Benchmark sample repositories prepared into a temporary data dir (deterministic)."""
    from repopilot.evaluation.prepare import prepare_all

    os.environ.update(GIT_ENV)
    data = tmp_path_factory.mktemp("prepared")
    s = Settings(mode="local", data_dir=data)
    lock = prepare_all(s)
    return s, lock


@pytest.fixture(scope="session")
def docker_sandbox():
    from repopilot.sandbox.docker_runner import DockerSandbox

    sb = DockerSandbox()
    status = sb.status()
    if not status.get("available"):
        pytest.skip(f"Docker sandbox unavailable: {status.get('reason')}")
    return sb


class FakeRunner:
    """Test double for TestRunner: returns scripted statuses without executing anything."""

    sandbox = None

    def __init__(self, before: str = "failed", after: Optional[List[str]] = None):
        self.before = before
        self.after = list(after or ["passed"])
        self.calls: List[tuple] = []

    def run(self, workspace, files, commands, phase, extra_files=None, patch=None):
        self.calls.append((phase, [c.id for c in commands]))
        if phase == "before_patch":
            return [TestResult(c.id, c.kind, phase, c.display(), self.before, 1 if self.before == "failed" else 0)
                    for c in commands]
        status = self.after.pop(0) if len(self.after) > 1 else self.after[0]
        return [TestResult(c.id, c.kind, phase, c.display(), status, 0 if status == "passed" else 1) for c in commands]

    def search(self, *a, **k):
        raise AssertionError("search not expected")


@pytest.fixture
def fake_runner():
    return FakeRunner


def with_mode(s: Settings, mode: str) -> Settings:
    return replace(s, mode=mode)
