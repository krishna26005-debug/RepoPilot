"""Metric calculations with explicit denominators."""

from __future__ import annotations

from statistics import mean, median
from typing import Dict, List, Optional


def rate(num: int, den: int) -> dict:
    return {"num": num, "den": den, "rate": round(num / den, 4) if den else None}


def file_ranks(ranked_paths: List[str], gold: List[str]) -> Dict[str, Optional[int]]:
    return {g: (ranked_paths.index(g) + 1 if g in ranked_paths else None) for g in gold}


def retrieval_case_metrics(ranked_paths: List[str], gold: List[str], symbols: List[str], gold_symbols: List[str]) -> dict:
    ranks = file_ranks(ranked_paths, gold)
    found = [r for r in ranks.values() if r is not None]
    first = min(found) if found else None
    out = {"gold_ranks": ranks, "first_gold_rank": first, "mrr": round(1 / first, 4) if first else 0.0}
    for k in (1, 3, 5):
        out[f"all_gold_in_top{k}"] = all(r is not None and r <= k for r in ranks.values())
        out[f"recall@{k}"] = round(sum(1 for r in ranks.values() if r is not None and r <= k) / len(gold), 4)
    if symbols:
        tails = [s.rsplit(".", 1)[-1] for s in symbols[:5]]
        out["symbol_hit@5"] = any(g in tails or g in symbols[:5] for g in gold_symbols)
    else:
        out["symbol_hit@5"] = None
    return out


def aggregate_retrieval(rows: List[dict]) -> dict:
    n = len(rows)
    agg = {"cases": n}
    for k in (1, 3, 5):
        agg[f"all_gold_in_top{k}"] = rate(sum(r[f"all_gold_in_top{k}"] for r in rows), n)
        agg[f"mean_recall@{k}"] = round(mean(r[f"recall@{k}"] for r in rows), 4) if n else None
    agg["mrr"] = round(mean(r["mrr"] for r in rows), 4) if n else None
    sym = [r["symbol_hit@5"] for r in rows if r["symbol_hit@5"] is not None]
    agg["symbol_hit@5"] = rate(sum(sym), len(sym)) if sym else None
    agg["mean_context_chars"] = round(mean(r["context_chars"] for r in rows)) if n else None
    agg["median_retrieval_ms"] = round(median(r["retrieval_ms"] for r in rows), 2) if n else None
    return agg


def aggregate_repair(rows: List[dict]) -> dict:
    """rows: one per case for a single configuration."""
    n = len(rows)
    patch_cases = [r for r in rows if r["expected_outcome"] == "patch"]
    clar_cases = [r for r in rows if r["expected_outcome"] == "needs_clarification"]
    proposed = [r for r in patch_cases if r["patch_generated"]]
    return {
        "cases_attempted": n,
        "patch_cases": len(patch_cases),
        "clarification_cases": len(clar_cases),
        "patches_generated": rate(len(proposed), len(patch_cases)),
        "patches_valid_and_applied": rate(sum(r["patch_applied"] for r in patch_cases), len(patch_cases)),
        "reproduction_pass_after_patch": rate(sum(r["repro_after"] == "passed" for r in patch_cases), len(patch_cases)),
        "regression_pass_after_patch": rate(sum(r["regression_after"] == "passed" for r in patch_cases), len(patch_cases)),
        "hidden_validation_pass": rate(sum(r["hidden"] == "passed" for r in patch_cases), len(patch_cases)),
        "overfit_patches": rate(sum(r["category"] == "overfit_to_reproduction" for r in patch_cases), len(proposed)),
        "correct_clarifications": rate(sum(r["category"] == "correct_clarification" for r in clar_cases), len(clar_cases)),
        "environment_failures": rate(sum(r["category"] in ("environment_error", "error") for r in rows), n),
        "median_runtime_s": round(median(r["runtime_s"] for r in rows), 2) if n else None,
        "total_runtime_s": round(sum(r["runtime_s"] for r in rows), 2),
        "categories": _count(r["category"] for r in rows),
    }


def _count(items) -> dict:
    out: Dict[str, int] = {}
    for i in items:
        out[i] = out.get(i, 0) + 1
    return dict(sorted(out.items()))
