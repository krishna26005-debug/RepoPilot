"""Thin, shell-free wrapper around the git CLI."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Dict, Optional, Sequence


class GitError(RuntimeError):
    pass


def git(args: Sequence[str], cwd: Path, env: Optional[Dict[str, str]] = None, input_bytes: bytes | None = None,
        timeout: int = 60) -> str:
    """Run `git <args>` without a shell and return stdout (raises GitError on failure)."""
    full_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1"}
    if env:
        full_env.update(env)
    try:
        proc = subprocess.run(
            ["git", *args], cwd=str(cwd), env=full_env, input=input_bytes, capture_output=True, timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise GitError("git executable not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {' '.join(args[:2])} timed out") from exc
    if proc.returncode != 0:
        raise GitError(f"git {' '.join(args[:3])} failed: {proc.stderr.decode('utf-8', 'replace').strip()[:500]}")
    return proc.stdout.decode("utf-8", "replace")
