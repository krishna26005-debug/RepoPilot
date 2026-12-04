"""Render markdown tables from an experiment result JSON (numbers are copied, never typed by hand)."""

from __future__ import annotations


def _r(m) -> str:
    if m is None:
        return "n/a"
    if isinstance(m, dict):
        return f"{m['num']}/{m['den']}" + (f" ({m['rate'] * 100:.0f}%)" if m["rate"] is not None else "")
    return str(m)


def repair_table(result: dict, split: str) -> str:
    rows = [
        ("Cases attempted", "cases_attempted"), ("Patch-expected cases", "patch_cases"),
        ("Clarification-expected cases", "clarification_cases"),
        ("Patches generated", "patches_generated"), ("Patches valid & applied", "patches_valid_and_applied"),
        ("Reproduction test passes after patch", "reproduction_pass_after_patch"),
        ("Regression suite passes after patch", "regression_pass_after_patch"),
        ("**Hidden validation tests pass**", "hidden_validation_pass"),
        ("Patches that overfit the reproduction test", "overfit_patches"),
        ("Correct clarification requests", "correct_clarifications"),
        ("Environment / pipeline failures", "environment_failures"),
        ("Median runtime per case (s)", "median_runtime_s"), ("Total runtime (s)", "total_runtime_s"),
    ]
    cfgs = list(result["repair"])
    out = ["| Metric | " + " | ".join(cfgs) + " |", "|---|" + "---|" * len(cfgs)]
    for label, key in rows:
        out.append(f"| {label} | " + " | ".join(_r(result["repair"][c]["by_split"][split][key]) for c in cfgs) + " |")
    return "\n".join(out)


def retrieval_table(result: dict, split: str) -> str:
    names = list(result["retrieval"])
    rows = [("All gold files in top-1", "all_gold_in_top1"), ("All gold files in top-3", "all_gold_in_top3"),
            ("All gold files in top-5", "all_gold_in_top5"), ("Mean recall@3", "mean_recall@3"), ("MRR", "mrr"),
            ("Gold symbol in top-5 symbols", "symbol_hit@5"), ("Mean context size (chars)", "mean_context_chars"),
            ("Median retrieval time (ms)", "median_retrieval_ms")]
    key = "all" if split == "all" else None
    out = ["| Metric | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for label, k in rows:
        vals = []
        for n in names:
            agg = result["retrieval"][n]["all"] if key else result["retrieval"][n]["by_split"][split]
            vals.append(_r(agg[k]))
        out.append(f"| {label} | " + " | ".join(vals) + " |")
    return "\n".join(out)


def per_case_table(result: dict, split: str) -> str:
    cfgs = list(result["repair"])
    out = ["| Case | Category | Expected | " + " | ".join(cfgs) + " |", "|---|---|---|" + "---|" * len(cfgs)]
    rows = {c: {r["case_id"]: r for r in result["repair"][c]["per_case"] if r["split"] == split} for c in cfgs}
    for cid, r0 in rows[cfgs[0]].items():
        out.append(f"| {cid} | {r0['category_label']} | {r0['expected_outcome']} | " +
                   " | ".join(f"`{rows[c][cid]['category']}`" for c in cfgs) + " |")
    return "\n".join(out)


def search_efficiency_table(result: dict, split: str) -> str:
    """Sandboxed candidate evaluations needed before the first passing patch (successful cases only)."""
    cfgs = list(result["repair"])
    rows = {c: {r["case_id"]: r for r in result["repair"][c]["per_case"] if r["split"] == split} for c in cfgs}
    ok_all = [cid for cid in rows[cfgs[0]] if all(rows[c][cid]["category"] == "passed_hidden_validation" for c in cfgs)]
    out = ["| Case (solved by all configs) | " + " | ".join(f"{c}: evaluations / generated" for c in cfgs) + " |",
           "|---|" + "---|" * len(cfgs)]
    for cid in ok_all:
        out.append(f"| {cid} | " + " | ".join(
            f"{rows[c][cid]['candidates_evaluated']} / {rows[c][cid]['candidates_generated']}" for c in cfgs) + " |")
    out.append("| **Total evaluations** | " + " | ".join(
        str(sum(rows[c][cid]["candidates_evaluated"] for cid in ok_all)) for c in cfgs) + " |")
    return "\n".join(out)


def oracle_table(result: dict) -> str:
    oc = result.get("oracle_check")
    if not oc:
        return "_oracle check not run_"
    out = ["| Case | Repro before | Hidden on buggy base | Repro after | Regression after | Hidden after | OK |",
           "|---|---|---|---|---|---|---|"]
    for r in oc["cases"]:
        out.append(f"| {r['case_id']} | {r['repro_before']} | {r['hidden_on_buggy_base']} | {r['repro_after']} | "
                   f"{r['regression_after']} | {r['hidden_after']} | {'yes' if r['ok'] else 'NO'} |")
    out.append(f"\n{oc['ok_count']}/{len(oc['cases'])} cases behave as designed.")
    return "\n".join(out)


def render(result: dict) -> str:
    parts = [f"# Generated tables — {result['experiment_id']}",
             f"Started {result['started_at']}, finished {result.get('finished_at')}.", "",
             f"Environment: `{result['environment']}`", "", f"Model: {result['model']['note']}", ""]
    for split in result["splits"]:
        parts += [f"## Repair — {split} split", repair_table(result, split), "", per_case_table(result, split), ""]
        parts += [f"### Search cost — {split} split", search_efficiency_table(result, split), ""]
        parts += [f"## Retrieval — {split} split", retrieval_table(result, split), ""]
    parts += ["## Retrieval — all cases", retrieval_table(result, "all"), "", "## Oracle sanity check", oracle_table(result)]
    return "\n".join(parts) + "\n"
