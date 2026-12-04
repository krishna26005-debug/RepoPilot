"""Create the sample git repositories and per-case base commits under .data/repos."""

import json
import sys

from repopilot.evaluation.benchmark import validate_benchmark
from repopilot.evaluation.prepare import prepare_all

if __name__ == "__main__":
    problems = validate_benchmark()
    if problems:
        print("Benchmark validation failed:\n  " + "\n  ".join(problems))
        sys.exit(1)
    lock = prepare_all()
    print(json.dumps(lock, indent=2))
