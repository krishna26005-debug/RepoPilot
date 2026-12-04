"""Host side of the Docker sandbox.

Each job runs in a fresh container:
  --network none, non-root uid 10001, --read-only root filesystem, a size-capped
  tmpfs at /tmp, memory/CPU/pids limits, all capabilities dropped,
  no-new-privileges, and NO bind mounts or Docker socket. The workspace is sent
  as a gzip tar over stdin; results come back on stdout. No host environment
  variables are passed in.
"""

from __future__ import annotations

import json
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from typing import List, Optional

from ..config import PROJECT_ROOT, SandboxConfig

BEGIN, END = "REPOPILOT_RESULT_BEGIN", "REPOPILOT_RESULT_END"


class SandboxUnavailable(RuntimeError):
    pass


@dataclass
class SandboxRun:
    ok: bool
    result: Optional[dict]
    error: str = ""
    duration_s: float = 0.0
    container: str = ""
    docker_exit_code: Optional[int] = None
    timed_out: bool = False
    isolation: dict = field(default_factory=dict)


class DockerSandbox:
    kind = "docker"

    def __init__(self, cfg: SandboxConfig = SandboxConfig()):
        self.cfg = cfg

    # ----------------------------------------------------------- environment
    def status(self) -> dict:
        try:
            proc = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True,
                                  timeout=15)
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return {"available": False, "reason": f"docker not usable: {exc.__class__.__name__}"}
        if proc.returncode != 0:
            return {"available": False, "reason": "docker daemon not reachable"}
        img = subprocess.run(["docker", "image", "inspect", self.cfg.image, "--format", "{{.Id}}"],
                             capture_output=True, timeout=15)
        return {"available": img.returncode == 0, "server_version": proc.stdout.decode().strip(),
                "image": self.cfg.image, "image_present": img.returncode == 0,
                "reason": "" if img.returncode == 0 else f"image {self.cfg.image} not built (run scripts/build_sandbox.py)"}

    def build_image(self) -> None:
        subprocess.run(["docker", "build", "-q", "-f", str(PROJECT_ROOT / "docker" / "sandbox" / "Dockerfile"),
                        "-t", self.cfg.image, str(PROJECT_ROOT)], check=True, timeout=900)

    def docker_args(self, name: str) -> List[str]:
        c = self.cfg
        return [
            "docker", "run", "--rm", "-i", "--name", name,
            "--network", "none",
            "--user", c.user,
            "--read-only",
            "--tmpfs", f"/tmp:rw,exec,nosuid,nodev,size={c.tmpfs_size}",
            "--memory", c.memory, "--memory-swap", c.memory,
            "--cpus", c.cpus,
            "--pids-limit", str(c.pids_limit),
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--ulimit", "nofile=256:256",
            c.image,
        ]

    def isolation_summary(self) -> dict:
        c = self.cfg
        return {"runtime": "docker", "image": c.image, "network": "none", "user": c.user, "read_only_rootfs": True,
                "tmpfs": f"/tmp ({c.tmpfs_size})", "memory": c.memory, "cpus": c.cpus, "pids_limit": c.pids_limit,
                "capabilities": "all dropped", "no_new_privileges": True, "host_mounts": "none",
                "env_passed": "none", "docker_socket": "not mounted"}

    # ------------------------------------------------------------------- run
    def run_job(self, job: dict, timeout_s: float) -> SandboxRun:
        name = f"repopilot-{uuid.uuid4().hex[:12]}"
        payload = json.dumps(job).encode("utf-8")
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(self.docker_args(name), input=payload, capture_output=True, timeout=timeout_s)
        except FileNotFoundError:
            raise SandboxUnavailable("docker executable not found")
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True, timeout=30)
            return SandboxRun(False, None, f"sandbox job exceeded {timeout_s:.0f}s and was killed",
                              time.perf_counter() - t0, name, None, True, self.isolation_summary())
        dur = time.perf_counter() - t0
        out = proc.stdout.decode("utf-8", "replace")
        if BEGIN in out and END in out:
            body = out.split(BEGIN, 1)[1].split(END, 1)[0].strip()
            try:
                result = json.loads(body)
            except json.JSONDecodeError:
                return SandboxRun(False, None, "harness returned malformed JSON", dur, name, proc.returncode,
                                  isolation=self.isolation_summary())
            return SandboxRun(bool(result.get("ok")), result, result.get("error", ""), dur, name, proc.returncode,
                              isolation=self.isolation_summary())
        err = proc.stderr.decode("utf-8", "replace")[-800:]
        return SandboxRun(False, None, f"container failed (exit {proc.returncode}): {err}", dur, name,
                          proc.returncode, isolation=self.isolation_summary())
