"""Build the test-execution sandbox image (repopilot-sandbox:1) and print its isolation settings.

Usage:  python scripts/build_sandbox.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from repopilot.sandbox.docker_runner import DockerSandbox  # noqa: E402


def main() -> int:
    sb = DockerSandbox()
    print(f"building {sb.cfg.image} from docker/sandbox/Dockerfile ...")
    sb.build_image()
    status = sb.status()
    print(json.dumps({"status": status, "isolation": sb.isolation_summary()}, indent=2))
    return 0 if status.get("available") else 1


if __name__ == "__main__":
    raise SystemExit(main())
