# Failure Analysis

Source: `reports/results/exp-20261204T141544Z.json`, per-case rows under `repair.<config>.per_case` and `retrieval.<config>.per_case`. Gold ranks are from the evaluator-only labels.

## Held-out failures (5 of 9 patch cases, both configurations)

| Case | Bug (evaluator view) | Gold rank: baseline → RepoPilot | Category: baseline / RepoPilot | Why the system failed |
|---|---|---|---|---|
| IK-002 | Tax computed on the pre-discount subtotal: `tax_for(base, …)` instead of `tax_for(discounted, …)` | 1 → 1 | no_candidate_passed / same | The fix swaps one variable for another. The mutation operators change operators and constants, never identifiers. |
| IK-003 | Validation `if self.unit_price < 0: raise ValueError` was deleted | 1 → 1 | no_candidate_passed / same | The fix needs **new code**, which the strategy cannot add. |
| IK-005 | UK missing from `SUPPORTED_REGIONS` **and** missing from the VAT table (2 files) | models.py 2 → 1, tax.py 4 → 3 | relevant_file_not_retrieved / no_candidate_passed | Multi-file change that needs new entries. RepoPilot retrieved both files and the baseline did not, but neither can add tuple items or dict entries. |
| TB-003 | Type check for `priority` removed; a string priority causes a 500 | 4 → 3 | relevant_file_not_retrieved / no_candidate_passed | Needs a new `isinstance` branch. Better retrieval brought the file into the top 3, but the fix is out of the strategy's reach. |
| TK-003 | `math.ceil(count / wpm)` replaced by `count // wpm` | 1 → 1 | no_candidate_passed / same | The fix needs ceiling division (`math.ceil`), which is not reachable with one operator or constant edit. |

Development failures, for completeness:
- TB-001 needs a missing 404 branch.
- TK-001 needs a missing empty-input guard.
- TK-004 needs a regex character class changed to `[...]+`.

All are "new code / non-operator edit" failures with the gold file ranked 1st or 2nd.

## Patterns

1. **The repair strategy is the bottleneck, not retrieval.** For RepoPilot, the gold file(s) were inside the explored top-3 in **all 8** failed patch cases across both splits. For the baseline this held in 6 of 8; the exceptions are IK-005 and TB-003. The template search can fix only single-token operator or constant bugs. Every failure needed new code, a different identifier, or a function call. This is the strongest argument for a model-backed strategy, which RepoPilot supports but could not be measured here.
2. **Retrieval made bugs reachable but not fixable.** IK-005 and TB-003 moved from "relevant file not retrieved" to "retrieved but no candidate passed". This is a real but invisible improvement, because the headline repair rate did not change.
3. **Search cost depends on rank, not on the bug.** In IK-004 (1 vs 6 evaluations) and TK-002 (3 vs 14), the symbol-aware ranker put the faulty function first. In TB-002 and TK-005 both rankers explored the faulty function at the same position, so the counts were equal.
4. **No overfitting observed (0/4).** All 4 generated patches also passed the hidden tests. This should not be over-read: with stronger hidden tests or more permissive mutations, overfit patches are expected. The v1.0.0 benchmark showed how easily weak hidden tests hide them.
5. **Clarification worked as designed (2/2 across splits)**, but only because the ambiguous issues came without a reproduction test. The deterministic strategy asks for clarification whenever there is no repro test. It does not understand ambiguity.

## Patches that need a human reviewer's judgement

- **TB-002**: `end = start + page_size - 1` → `end = start + page_size - 0`. It passes reproduction, regression and hidden tests. A human would write `start + page_size`. This shows why RepoPilot stops at "ready for review" and never claims correctness.
- **TK-005**: `<` → `<=` inside a wrap-width comparison. It is correct and minimal, but the hidden tests are the only evidence for the boundary behaviour.

## Real-world retrieval misses (SWE-bench Lite sample, 36 issues)

Source: `reports/results/swe-20261204T162006Z.json`. RepoPilot ranked the gold file lower than the keyword baseline on 10 of 36 issues, and did not rank it at all on 5. The reasons below come from reading each issue's title, RepoPilot's top files, and the gold file. They are observations, not measured causes.

| Issue | Baseline → RepoPilot rank | What happened |
|---|---|---|
| matplotlib-25332 | 37 → unranked | "Unable to pickle figure with aligned labels". The fix is in a helper (`cbook.py`) the issue never mentions. RepoPilot ranked `figure.py` and an `align_ylabels` gallery example first. |
| xarray-4248 | 18 → unranked | Feature request ("show units in dataset overview"). The gold `formatting.py` is never named, and RepoPilot's list was only 12 files long. |
| pytest-9359 | 43 → unranked | Assertion output shows an extra line. The cause is in source-range extraction (`_code/source.py`), far from the terminal/reporting words in the issue. List length 7. |
| sphinx-11445 | 95 → unranked | `rst_prolog` bug fixed in `util/rst.py`. The issue's quick-start reproduction steps pulled `cmd/quickstart.py` and `cmd/build.py` to the top. |
| sympy-12236 | 266 → unranked | "Wrong result with apart". The fix is in a polynomial domain class. The `>>>` session transcript in the issue matched `sympy/interactive/*`. |
| pylint-7114 / 7080 | 29 → 140, 44 → 121 | `expand_modules.py` is the gold file for both. 7080's issue is about 25K characters of pasted output, which dilutes the signal. Checker modules and `doc/data/messages/` examples outranked it. |
| requests-2674 | 1 → 6 | "urllib3 exceptions passing through". The vendored `requests/packages/urllib3/*` files matched the names literally. The fix is in the wrapper (`adapters.py`). |
| flask-5063, matplotlib-25079 | 2 → 4, 9 → 10 | Small losses. |

**Patterns**
1. **Symptom far from cause.** In most misses the issue describes behaviour at the API surface, and the fixed file is a lower-level helper the issue never names. Lexical and structural signals can't bridge that. It needs semantic understanding, for example a model reading candidate code.
2. **Short candidate lists.** RepoPilot only ranks files reached by FTS hits or structural links (median 26 files). That's fine when the gold file is there, but anything outside the list scores 0.
3. **Non-library code competes.** Docs, gallery examples, tutorials and vendored packages are indexed and can outrank library code.
4. **Pasted logs and sessions add noise**, for example the 25K-character pylint issue and the `>>>` transcripts.

These are **not** fixed in this version. Changing the retriever after looking at these 36 cases would make them a tuning set, so any fix (for example down-weighting `doc/`, `examples/` and vendored paths) must be evaluated on a fresh sample of Lite instances that excludes these 36.

## Infrastructure failures

0 environment or pipeline failures in 32 runs (16 cases × 2 configurations), plus 0/16 in the oracle replay. The first full SWE-bench retrieval run crashed at case 13 of 36: workspace ids built from instance ids contained underscores, which `WorkspaceManager` correctly rejects. It was fixed (`workspace_id()`, with a test over all 36 ids) and the whole track was re-run from scratch. The reported numbers come only from the complete re-run. Problems found during development and fixed include: the reproduction test was collected by the regression suite, a trace key collided, and hidden tests were weak in v1.0.0.

## What would change these results

- A model-backed patch strategy (the `LLMPatchAgent` is implemented and tested with a scripted double), evaluated on the same held-out cases.
- More mutation operators, for example identifier swaps among in-scope names and statement insertion from templates. Each would need to be frozen before a new held-out set is evaluated, because the current held-out set is now "seen".
- A larger external evaluation. The 36-issue SWE-bench Lite retrieval track exists now. Next would be a fresh, non-overlapping sample to test retrieval changes, and SWE-bench-style repair grading, which needs per-project environments the offline sandbox does not have.
