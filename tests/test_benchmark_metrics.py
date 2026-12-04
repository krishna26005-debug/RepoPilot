import json

import pytest

from repopilot.agents.mutations import generate_candidates
from repopilot.config import REPORTS_DIR
from repopilot.evaluation.benchmark import load_cases, load_manifest, validate_benchmark
from repopilot.evaluation.metrics import aggregate_repair, aggregate_retrieval, rate, retrieval_case_metrics
from repopilot.evaluation.prepare import apply_injection, reference_patch


def test_benchmark_manifest_is_valid():
    assert validate_benchmark() == []
    m = load_manifest()
    cases = load_cases()
    assert len(cases) == 16
    assert {c.split for c in cases} == {"development", "test"}
    assert sum(c.split == "test" for c in cases) == 10


def test_splits_do_not_overlap():
    dev = {c.case_id for c in load_cases("development")}
    test = {c.case_id for c in load_cases("test")}
    assert dev and test and not dev & test


@pytest.mark.parametrize("case", load_cases(), ids=lambda c: c.case_id)
def test_reference_patch_reverses_injection(case):
    """Applying the evaluator's reference patch to the buggy files must restore the clean fixture exactly."""
    from repopilot.config import PROJECT_ROOT
    from repopilot.evaluation.prepare import read_fixture
    from repopilot.patches.unidiff import apply_file_patch, parse_unified_diff

    if not case.load_eval()["bug_injection"]:
        assert case.load_eval()["expected_outcome"] == "needs_clarification" and reference_patch(case) == ""
        return
    src = next(r for r in load_manifest()["repositories"] if r["name"] == case.repository)
    clean = read_fixture(PROJECT_ROOT / src["source"])
    buggy = apply_injection(clean, case.load_eval()["bug_injection"])
    fps = parse_unified_diff(reference_patch(case))
    assert fps
    for fp in fps:
        assert apply_file_patch(buggy[fp.path].decode(), fp) == clean[fp.path].decode()


def test_prepare_is_deterministic(prepared, tmp_path):
    from repopilot.config import Settings
    from repopilot.evaluation.prepare import prepare_all

    _, lock1 = prepared
    lock2 = prepare_all(Settings(data_dir=tmp_path / "again"))
    assert lock1["cases"] == lock2["cases"], "same fixtures must give identical commits"


def test_apply_injection_requires_exact_single_match():
    files = {"a.py": b"x = 1\nx = 1\n"}
    with pytest.raises(Exception):
        apply_injection(files, [{"path": "a.py", "find": "x = 1", "replace": "x = 2"}])


def test_rate_and_retrieval_metrics():
    assert rate(1, 4) == {"num": 1, "den": 4, "rate": 0.25}
    assert rate(0, 0)["rate"] is None
    m = retrieval_case_metrics(["b.py", "a.py", "c.py"], ["a.py"], ["f"], ["f"])
    assert m["first_gold_rank"] == 2 and m["mrr"] == 0.5 and not m["all_gold_in_top1"] and m["all_gold_in_top3"]
    multi = retrieval_case_metrics(["a.py", "x.py", "y.py", "b.py"], ["a.py", "b.py"], [], [])
    assert not multi["all_gold_in_top3"] and multi["recall@3"] == 0.5 and multi["symbol_hit@5"] is None
    miss = retrieval_case_metrics(["x.py"], ["a.py"], [], [])
    assert miss["mrr"] == 0.0 and miss["first_gold_rank"] is None


def test_aggregate_retrieval_shows_denominators():
    rows = [dict(retrieval_case_metrics(["a.py"], ["a.py"], [], []), context_chars=10, retrieval_ms=1.0),
            dict(retrieval_case_metrics(["x.py", "a.py"], ["a.py"], [], []), context_chars=30, retrieval_ms=3.0)]
    agg = aggregate_retrieval(rows)
    assert agg["all_gold_in_top1"] == {"num": 1, "den": 2, "rate": 0.5} and agg["mrr"] == 0.75


def test_aggregate_repair_counts_overfit_against_generated_patches():
    base = dict(patch_generated=True, patch_applied=True, repro_after="passed", regression_after="passed",
                runtime_s=1.0, expected_outcome="patch")
    rows = [dict(base, hidden="passed", category="passed_hidden_validation"),
            dict(base, hidden="failed", category="overfit_to_reproduction"),
            dict(base, patch_generated=False, patch_applied=False, repro_after=None, regression_after=None, hidden=None,
                 category="no_candidate_passed"),
            dict(base, expected_outcome="needs_clarification", patch_generated=False, hidden=None,
                 category="correct_clarification")]
    agg = aggregate_repair(rows)
    assert agg["hidden_validation_pass"] == {"num": 1, "den": 3, "rate": 0.3333}
    assert agg["overfit_patches"]["num"] == 1 and agg["overfit_patches"]["den"] == 2
    assert agg["correct_clarifications"] == {"num": 1, "den": 1, "rate": 1.0}


def test_mutation_candidates_are_small_valid_diffs():
    src = "def is_adult(age):\n    return age > 18\n"
    cands = generate_candidates([("m.py", "is_adult", 1)], {"m.py": src}, limit=50)
    ops = {(c["before"], c["after"]) for c in cands}
    assert any(">=" in after for _, after in ops)
    for c in cands:
        assert "--- a/m.py\n+++ b/m.py" in c["diff"] and c["path"] == "m.py"
    assert len(generate_candidates([("m.py", "is_adult", 1)], {"m.py": src}, limit=2)) == 2


def test_published_results_match_saved_experiment():
    """Numbers shown in the UI/README come from reports/results/latest.json."""
    latest = json.loads((REPORTS_DIR / "results" / "latest.json").read_text(encoding="utf-8"))
    rp = latest["repair"]["repopilot"]["by_split"]["test"]
    assert rp["hidden_validation_pass"]["den"] == 9
    assert latest["benchmark"]["version"] == load_manifest()["version"]
