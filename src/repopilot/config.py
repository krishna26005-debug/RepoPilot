"""Runtime configuration, read from environment variables.

No secrets are stored here; provider credentials are read by the provider SDKs
from the environment at call time.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_DIR = PROJECT_ROOT / "benchmarks"
REPORTS_DIR = PROJECT_ROOT / "reports"
RECORDED_RUNS_DIR = REPORTS_DIR / "runs"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Limits:
    """Hard limits applied to every run."""

    max_index_files: int = 2000
    max_file_bytes: int = 200_000
    max_patch_files: int = 3
    max_patch_changed_lines: int = 80
    max_patch_bytes: int = 20_000
    max_search_candidates: int = 80
    max_agent_tool_calls: int = 12
    max_revisions: int = 1
    test_timeout_s: int = 60
    search_budget_s: int = 240
    context_char_budget: int = 24_000
    tool_output_chars: int = 6_000


@dataclass(frozen=True)
class SandboxConfig:
    image: str = "repopilot-sandbox:1"
    memory: str = "512m"
    cpus: str = "1"
    pids_limit: int = 128
    tmpfs_size: str = "128m"
    user: str = "10001:10001"


@dataclass(frozen=True)
class Settings:
    mode: str = "local"  # "local" (execution allowed) or "public" (read-only recorded runs)
    data_dir: Path = PROJECT_ROOT / ".data"
    allowed_roots: tuple = ()
    provider: str = "none"
    model: str = ""
    limits: Limits = field(default_factory=Limits)
    sandbox: SandboxConfig = field(default_factory=SandboxConfig)

    @property
    def repos_dir(self) -> Path:
        return self.data_dir / "repos"

    @property
    def workspaces_dir(self) -> Path:
        return self.data_dir / "workspaces"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "repopilot.sqlite3"

    @property
    def is_public(self) -> bool:
        return self.mode == "public"


def get_settings() -> Settings:
    mode = os.environ.get("REPOPILOT_MODE", "local").strip().lower()
    if mode not in {"local", "public"}:
        mode = "public"  # fail closed
    data_dir = Path(os.environ.get("REPOPILOT_DATA_DIR", PROJECT_ROOT / ".data"))
    roots = tuple(
        Path(p).resolve() for p in os.environ.get("REPOPILOT_ALLOWED_ROOTS", "").split(os.pathsep) if p.strip()
    )
    limits = Limits(test_timeout_s=_env_int("REPOPILOT_TEST_TIMEOUT_S", 60))
    return Settings(
        mode=mode,
        data_dir=data_dir,
        allowed_roots=roots,
        provider=os.environ.get("REPOPILOT_PROVIDER", "none").strip().lower(),
        model=os.environ.get("REPOPILOT_MODEL", "").strip(),
        limits=limits,
        sandbox=SandboxConfig(image=os.environ.get("REPOPILOT_SANDBOX_IMAGE", "repopilot-sandbox:1")),
    )
