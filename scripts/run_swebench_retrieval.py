"""External track: retrieval evaluation on a pinned 36-instance sample of SWE-bench Lite.

Downloads the pinned dataset file (checked by SHA-256), shallow-fetches each
instance's base commit from GitHub, then ranks files with both retrievers.
Nothing from the fetched repositories is executed. No patches, no tests, no model.

Usage (from the project root):
    python scripts/run_swebench_retrieval.py                 # prepare + evaluate all 36 cases
    python scripts/run_swebench_retrieval.py --prepare-only  # download/fetch only
    python scripts/run_swebench_retrieval.py --case django__django-15202

Data goes to <REPOPILOT_DATA_DIR>/swebench, or to REPOPILOT_SWEBENCH_DIR if set
(about 170 MB; keep it out of synced folders such as OneDrive).
"""

import argparse
import sys
import time

from repopilot.evaluation import swebench


def render(result: dict) -> str:
    lines = [f"# SWE-bench Lite sample: retrieval results ({result['experiment_id']})", "",
             f"{result['benchmark']['cases']} real GitHub issues, {result['scope']}", "",
             "| Metric | Keyword baseline | RepoPilot symbol-aware |", "|---|---|---|"]
    lines += [f"| {m} | {b} | {p} |" for m, b, p in swebench.summary_pairs(result)]
    lines += ["", "| Instance | Gold file | Baseline rank | RepoPilot rank |", "|---|---|---|---|"]
    base = {r["case_id"]: r for r in result["retrieval"]["keyword_baseline"]["per_case"]}
    for r in result["retrieval"]["repopilot_symbol_aware"]["per_case"]:
        b = base[r["case_id"]]
        lines.append(f"| {r['case_id']} | `{', '.join(r['gold_files'])}` | {b['first_gold_rank'] or 'not ranked'} | "
                     f"{r['first_gold_rank'] or 'not ranked'} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prepare-only", action="store_true")
    ap.add_argument("--case", action="append", help="limit to these instance ids (repeatable); not saved as latest")
    args = ap.parse_args()
    problems = swebench.validate_manifest()
    if problems:
        print("manifest problems:", problems)
        return 2
    t0 = time.time()
    swebench.prepare()
    if args.prepare_only:
        return 0
    result = swebench.run_retrieval(only=args.case)
    result["wall_clock_s"] = round(time.time() - t0, 1)
    if args.case:
        print(render(result))
        return 0
    path = swebench.save(result)
    (path.parent / "swebench_latest_tables.md").write_text(render(result), encoding="utf-8")
    print(render(result))
    print(f"saved {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
