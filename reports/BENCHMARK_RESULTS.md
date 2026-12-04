# Benchmark Results

**Source of every number:** `reports/results/exp-20261204T141544Z.json` (also `latest.json`), benchmark `repopilot-synthetic` **v1.1.0**. Tables are generated locally by `src/repopilot/evaluation/report.py`.

**Read this first**
- **Synthetic, self-authored benchmark.** 16 cases on 3 small fixture repositories written for this project. Results do not transfer to real repositories.
- **No language model was used.** Both configurations use the same deterministic template search repair and differ **only in retrieval**. No LLM results exist.
- **Offline local runs.** Windows 11, Python 3.11.9, Docker 29.9.3, sandbox image `sha256:0cc0953…`. Runtimes are from one laptop.
- Hidden validation tests were never visible to the system. Retrieval weights were tuned on the 6 development cases only and frozen before the 10 held-out cases were run.

## Held-out test split (10 cases: 9 expect a patch, 1 expects clarification)

### Repair

| Metric | Keyword baseline | RepoPilot (symbol-aware) |
|---|---|---|
| Patches generated | 4/9 | 4/9 |
| Valid & applied | 4/9 | 4/9 |
| Reproduction passes after patch | 4/9 | 4/9 |
| Regression suite passes after patch | 4/9 | 4/9 |
| **Hidden validation passes** | **4/9** | **4/9** |
| Overfit to reproduction test | 0/4 | 0/4 |
| Correct clarification requests | 1/1 | 1/1 |
| Environment / pipeline failures | 0/10 | 0/10 |
| Median runtime per case | 4.87 s | 4.59 s |

Both configs fixed the same 4 bugs: IK-004, TB-002, TK-002 and TK-005.

### Retrieval

| Metric | Keyword baseline | RepoPilot (symbol-aware) |
|---|---|---|
| All gold files in top-1 | 6/10 | 7/10 |
| **All gold files in top-3** | **8/10** | **10/10** |
| All gold files in top-5 | 10/10 | 10/10 |
| Mean recall@3 | 0.85 | 1.00 |
| **MRR** | **0.825** | **0.933** |
| Gold symbol in top-5 symbols | n/a (no symbol ranking) | 10/10 |
| Mean context size | 3,241 chars | 3,159 chars |
| Median retrieval time | 0.46 ms | 1.21 ms |

### Search cost (cases both configs solved)

Sandboxed candidate evaluations before the first passing patch:

| Case | Baseline | RepoPilot |
|---|---|---|
| IK-004 | 6 | 1 |
| TB-002 | 27 | 27 |
| TK-002 | 14 | 3 |
| TK-005 | 8 | 8 |
| **Total** | **55** | **39** (−29%) |

## Development split (6 cases, used for tuning, not a fair estimate)

| Metric | Baseline | RepoPilot |
|---|---|---|
| Hidden validation passes | 2/5 | 2/5 |
| Correct clarification | 1/1 | 1/1 |
| Retrieval MRR | 0.833 | 0.889 |
| All gold in top-3 | 6/6 | 6/6 |
| Search cost (IK-001 + TB-004) | 30 | 12 |

## All 16 cases, retrieval only

MRR 0.828 → 0.917. All gold in top-3: 14/16 → 16/16. All gold in top-1: 10/16 → 12/16.

## External track: SWE-bench Lite sample (36 real GitHub issues, retrieval only)

**Source:** `reports/results/swe-20261204T162006Z.json` (also `swebench_latest.json`). Method: `docs/EVALUATION_METHODOLOGY.md` → *External track*.

- 36 instances of SWE-bench Lite (`test` split, HF revision `6ec7bb8`), 3 per project across 12 projects, chosen by a fixed hash rule.
- Retrievers see the problem statement only. Gold = the file edited by the merged upstream fix (Lite fixes are single-file).
- **Retrieval only.** No patches generated, no tests run, no model used. **No tuning** on these cases: the retrievers are exactly those frozen on the synthetic dev split.
- All 36 gold files were indexed (no case lost to the 20,000-file or 200 KB limits). Wall clock 12 min 40 s for all 36, almost all of it indexing (Django ≈ 45–60 s per commit).

| Metric | Keyword baseline | RepoPilot (symbol-aware) |
|---|---|---|
| **MRR** | **0.244** | **0.549** |
| Gold file at rank 1 | 4/36 | 16/36 |
| **Gold file in top-3** | **10/36** | **23/36** |
| Gold file in top-5 | 14/36 | 24/36 |
| Gold function/class in top-5 symbols | n/a | 14/36 |
| Mean context size | 28,484 chars | 16,093 chars |

Head to head, RepoPilot ranked the gold file higher on 23 issues, lower on 10, and the same on 3. On 5 issues RepoPilot did not rank the gold file at all, because its candidate list is short (median 26 files, vs about 264 for the keyword baseline). An unranked file scores 0 for MRR. Per-case ranks and the reasons for the misses are in `FAILURE_ANALYSIS.md`.

Compared with the synthetic held-out split (MRR 0.933, top-3 10/10), real issues are much harder: top-3 is 23/36 (64%). This is the more honest estimate of localisation quality.

## Benchmark sanity (oracle) check

The reference fix was replayed through the same pipeline: **16/16** cases behave as designed (v1.1.0). The earlier v1.0.0 run (`exp-20261204T141116Z`) found 3 cases whose hidden tests also passed on the buggy base. They were fixed in v1.1.0 without changing the system. See `docs/EVALUATION_METHODOLOGY.md`.

## What this does and does not show

- **Shows:** on this benchmark, symbol-aware retrieval ranked the relevant file(s) higher than keyword counting:
  - held-out MRR +0.108
  - every gold file in the top 3 for all 10 held-out cases, vs 8
  - 29% fewer sandboxed candidate evaluations on the cases both configs solved
- **Does not show:**
  - More bugs fixed. The repair rate is identical, and the bottleneck is the narrow mutation-based repair strategy (see `FAILURE_ANALYSIS.md`).
  - Anything about LLM patching.
  - Anything about real-world repair. The SWE-bench track measures localisation only, on 36 issues.
  - Statistical significance. With n = 10, one case moves a rate by 10 points. On SWE-bench (n = 36), one case is about 3 points, and per-project numbers (n = 3) are anecdotes.
