"""Run the RepoPilot benchmark: retrieval comparison, oracle sanity check, baseline vs RepoPilot repair.

Usage (from the project root):
    python scripts/run_benchmark.py                 # both splits, both configs, oracle check
    python scripts/run_benchmark.py --split test    # held-out split only
    python scripts/run_benchmark.py --export-runs   # also write recorded runs for the public demo
"""

import argparse
import json
import sys

from repopilot.config import RECORDED_RUNS_DIR, REPORTS_DIR
from repopilot.evaluation.experiment import run_experiment, save_experiment
from repopilot.evaluation.report import render
from repopilot.sandbox.docker_runner import DockerSandbox


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["development", "test", "both"], default="both")
    ap.add_argument("--no-oracle", action="store_true")
    ap.add_argument("--export-runs", action="store_true")
    args = ap.parse_args()
    status = DockerSandbox().status()
    if not status["available"]:
        print(f"Sandbox unavailable: {status.get('reason')}. Refusing to run untrusted tests.")
        return 2
    splits = ("development", "test") if args.split == "both" else (args.split,)
    result = run_experiment(splits=splits, with_oracle=not args.no_oracle)
    path = save_experiment(result)
    (REPORTS_DIR / "results" / "latest_tables.md").write_text(render(json.loads(path.read_text())), encoding="utf-8")
    print(f"saved {path}")
    if args.export_runs:
        RECORDED_RUNS_DIR.mkdir(parents=True, exist_ok=True)
        for cfg, data in result["repair"].items():
            for row in data["per_case"]:
                rec = row["record"]
                rec["recorded"] = True
                rec["recorded_from"] = {"experiment_id": result["experiment_id"], "config": cfg,
                                        "hidden_validation": row["hidden"], "evaluation_category": row["category"]}
                (RECORDED_RUNS_DIR / f"{row['case_id']}__{cfg}.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
        print(f"exported recorded runs to {RECORDED_RUNS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
