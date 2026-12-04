# Evaluation Methodology

## What is being measured

Two configurations are run on the **same** cases, with the **same** repair engine and the **same** sandbox. They differ only in retrieval:

| Config | Retriever | Patch strategy |
|---|---|---|
| `baseline` | `KeywordBaselineRetriever`: issue terms counted in each file, whole files as context | Template search repair (deterministic, no LLM) |
| `repopilot` | `SymbolAwareRetriever`: BM25 over AST symbol chunks plus structural signals, ranked symbols and snippets as context | Template search repair (same) |

So the experiment measures **retrieval quality** and **its effect on search cost and on which bugs become reachable**. It does not measure an LLM. No model provider was configured, so there are no LLM results.

## Benchmark: `repopilot-synthetic` v1.1.0

- 3 small fixture repositories written for this project:
  - `invoicekit`: invoices, discounts and tax, 20 tests
  - `taskboard`: a request-handler-style task API, 14 tests
  - `textkit`: text utilities, 14 tests
- 16 cases:
  - **6 development**: IK-001, TB-001, TB-004, TK-001, TK-004, TK-006
  - **10 held-out test**: IK-002, IK-003, IK-004, IK-005, TB-002, TB-003, TB-005, TK-002, TK-003, TK-005
- Bug types: boundary condition, broken calculation, input validation, missing error handling, incorrect API response, a multi-file change, and 2 deliberately ambiguous issues where the correct behaviour is to ask for clarification.
- Each case is an exact find/replace injection into the clean fixture, committed as an orphan commit with fixed author and date. Preparing twice gives identical commit hashes, which is tested.

**Synthetic and self-authored.** The same person built the system and wrote the cases. This is a controlled harness for comparing two retrievers and catching regressions. It is not evidence of performance on real repositories.

### What the system sees and what only the evaluator sees

| Data | Location | Who sees it |
|---|---|---|
| Issue title, body, reproduction steps, expected behaviour | `<case>/issue.json` | System |
| Reproduction test (like a user-supplied repro) | `<case>/repro_test.py` | System; injected into the sandbox as `repopilot_checks/test_repro_issue.py` |
| Relevant files and symbols (gold labels), bug injection, expected outcome | `<case>/eval/eval.json` | Evaluator only |
| Hidden validation tests | `<case>/eval/hidden_test.py` | Evaluator only; run after the run finishes, on the kept workspace |

`BenchmarkCase.agent_issue()` is the only path from case data into the workflow, and it reads agent-visible files only. `tests/test_indexing_retrieval.py` checks this for every case.

## Protocol

1. Retrieval weights were tuned on the **development split only**, then frozen (dev MRR went from 0.764 to 0.889 over the tuning iterations). Mutation operators were fixed before any run.
2. `python scripts/run_benchmark.py` runs, for each split and config, retrieval evaluation, a full pipeline run per case, and hidden-test evaluation. It then runs an **oracle sanity check**: the evaluator's reference fix is replayed through the same pipeline. The reproduction test must fail before and pass after. The hidden tests must fail on the buggy base and pass with the fix.
3. Results are written to `reports/results/<experiment_id>.json`, and `latest.json` (Markdown tables are generated locally, not committed). Showcase runs are exported to `reports/runs/`.

### Benchmark version history (nothing hidden)

v1.0.0 (experiment `exp-20261204T141116Z`): the oracle check failed for IK-004, TK-002 and TK-005. Their hidden tests **also passed on the buggy base**, so they could not detect an unfixed bug. The hidden tests were strengthened, the version bumped to 1.1.0, and everything re-run **without changing the system**: `exp-20261204T141544Z`, oracle 16/16. Both result files are kept. The headline repair numbers were the same in both versions (4/9 held-out for each config), but only v1.1.0 hidden tests are a valid check.

## Metrics

All rates are reported as `num/den`.

**Retrieval** (per case, against evaluator gold files):
- All gold files in top-k (k = 1, 3, 5). Multi-file cases need every gold file.
- Recall@k.
- MRR, using the first gold file.
- Gold symbol in the top-5 ranked symbols (symbol-aware only).
- Context size in characters. The token figure shown is characters/4, a stated heuristic and not a tokenizer.
- Retrieval time.

**Repair** (per config, over patch-expected cases unless noted):
- Patches generated.
- Valid and applied.
- Reproduction passes after the patch.
- Regression suite passes after the patch.
- **Hidden validation passes**: the main correctness signal, still only evidence.
- **Overfit**: passed reproduction and regression but failed hidden tests. The denominator is patches generated.
- Correct clarification requests, over clarification cases.
- Environment or pipeline failures, over all cases.
- Runtime.
- Failure category per case.

**Search cost**: sandboxed candidate evaluations before the first passing candidate, compared only on cases that both configs solved.

### Failure categories

| Category | Meaning |
|---|---|
| `passed_hidden_validation` | Patch passed reproduction, regression and hidden tests |
| `overfit_to_reproduction` | Passed reproduction and regression, failed hidden tests |
| `relevant_file_not_retrieved` | A gold file was outside the top-3 files the search explores |
| `no_candidate_passed` | The gold file was retrieved, but no single mutation made the tests pass |
| `correct_clarification` / `unwarranted_patch` | Behaviour on ambiguous cases |
| `environment_error` / `error` | Infrastructure or pipeline failure |

## External track: SWE-bench Lite sample (real issues, retrieval only)

The synthetic benchmark says nothing about real code, so a second, independent track uses real GitHub issues from [SWE-bench Lite](https://www.swebench.com/).

| | |
|---|---|
| Source | `princeton-nlp/SWE-bench_Lite`, split `test` (300 instances), Hugging Face revision `6ec7bb8…`. The parquet file is verified by SHA-256 on download. |
| Sample | 36 instances: for each of the 12 projects, the 3 with the lowest SHA-256(instance_id). The rule was fixed before any result was inspected and does not depend on difficulty. Stratified, so small projects are over-represented compared with Lite, where django and sympy are 64% of instances. |
| Manifest | `benchmarks/external/swebench_lite/manifest.json`: ids, repos, base commits, and a SHA-256 of each problem statement to detect dataset drift. **No issue text, patches or upstream code are stored in this repository.** |
| Agent-visible | `problem_statement` only (first line used as the title). Not used: `hints_text`, `test_patch`, `FAIL_TO_PASS`, `PASS_TO_PASS`. |
| Gold labels (evaluator-only) | The files edited by the merged fix (`patch`), and the innermost function/class enclosing each changed line, from the base commit's AST. An inserted line is attributed to the line before it (an approximation). |
| Repositories | Shallow-fetched (`--depth 1`) at each `base_commit`, so the fix is not in the fetched history. Fetched code is parsed and indexed, **never executed**. Data is stored in `REPOPILOT_SWEBENCH_DIR`, default `.data/swebench` (about 170 MB). |
| Index limits | Up to 20,000 files per repository (the interactive default is 2,000, which Django exceeds). The 200 KB per-file cap is unchanged; whether the gold file was indexable is recorded per case. |
| Tuning | None. The retrievers are exactly those frozen on the synthetic development split. Before the reported run, `django__django-15202` was run as a smoke test, and a first full run crashed after 12 cases (an id-format bug in the harness, not the retriever). No retrieval code or weight changed after either. |
| Metrics | Same retrieval metrics as above (MRR, gold in top-1/3/5, symbol hit@5). |

**Why there are no repair numbers on this track.** SWE-bench grading runs each project's own tests in a per-instance environment (pinned dependencies, compiled extensions such as astropy and scikit-learn, Django's own test runner). RepoPilot's sandbox is deliberately offline, cannot install packages, and only runs `python -m pytest` on allowlisted targets. Running SWE-bench grading would need a different, per-project image set. That is out of scope, so this track measures fault localisation only. Retrieval results do not imply any repair rate.

Run it with `python scripts/run_swebench_retrieval.py`. Results go to `reports/results/swe-<timestamp>.json` and `swebench_latest.json`.

## Interpreting the results honestly

- "Passed hidden tests" means passed *those* tests. It is not proof of correctness. TB-002's patch (`page_size - 1` → `page_size - 0`) passes everything but would deserve a human reviewer's comment.
- The improvement is in retrieval (MRR, top-3) and search cost. The two configs fixed the **same** 4 held-out bugs. Better retrieval did not translate into more fixes, because the bottleneck is the narrow repair strategy.
- With 10 held-out cases, one case changes a rate by 10 points. No statistical significance is claimed.
- Runtime numbers come from one Windows 11 laptop with Docker Desktop and are not a performance benchmark.
