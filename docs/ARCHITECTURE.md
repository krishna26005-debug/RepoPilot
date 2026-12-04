# Architecture

RepoPilot takes a Python repository and a bug report. It finds the code that is most likely responsible and reproduces the bug in an isolated container. It then proposes a small patch, validates it, and re-runs the tests in the container. It stops for a human decision and records every step in a structured trace.

It is a **single-process pipeline with one pluggable patch strategy**. It is not a multi-agent system.

```
issue (untrusted) ─┐
                   ▼
 ┌────────────┐  ┌───────────┐  ┌──────────┐  ┌───────────┐  ┌──────────┐
 │ 1 ingest   │→ │ 2 worktree│→ │ 3 index  │→ │ 4 retrieve│→ │ 5 plan   │
 │ approved   │  │ file      │  │ AST +    │  │ ranked    │  │ template │
 │ repo, base │  │ isolation │  │ FTS5     │  │ + reasons │  │          │
 │ commit,    │  └───────────┘  └──────────┘  └───────────┘  └────┬─────┘
 │ exclusions │                                                   ▼
 └────────────┘  ┌───────────┐  ┌──────────┐  ┌───────────┐  ┌──────────┐
                 │10 human   │← │ 9 test   │← │ 8 validate│← │6 reproduce│
                 │  review   │  │ sandbox  │  │ policy    │  │ sandbox  │
                 └───────────┘  └──────────┘  └─────▲─────┘  └────┬─────┘
                                                    │   ┌──────────▼─────┐
                                                    └───│ 7 patch strategy│
                                                        │ template search │
                                                        │ OR one LLM agent│
                                                        └────────────────┘
       every step → TraceRecorder (redacted JSON) → SQLite RunStore / reports/runs/*.json
```

## Components

| Package (`src/repopilot/`) | Responsibility | Key file |
|---|---|---|
| `config.py` | Env-driven settings. Mode is `local` or `public`, and an unknown mode falls back to `public` (fail closed). Holds the hard limits. | `config.py` |
| `repositories/` | Approved-repository registry, ingestion (`git ls-tree` of a pinned commit, exclusion of secrets, binaries, large files and symlinks), `git worktree` workspaces | `registry.py`, `ingest.py`, `workspace.py` |
| `indexing/` | Python `ast` symbols (classes, functions, methods, signatures, docstrings, line ranges, calls), imports, test↔source links, caller map, SQLite FTS5 index (`porter unicode61`) | `python_ast.py`, `index.py` |
| `retrieval/` | `KeywordBaselineRetriever` (term counts, whole files) and `SymbolAwareRetriever` (BM25 + structural signals, each ranking explained in words) | `baseline.py`, `symbol_aware.py` |
| `agents/` | Patch strategies behind one protocol: `TemplateSearchRepair` (deterministic, no LLM) and `LLMPatchAgent` (single agent, read-only tools, tool-call budget). Model providers: Anthropic, OpenAI-compatible (e.g. Ollama), and a scripted test double. | `search_repair.py`, `mutations.py`, `llm_agent.py`, `providers/` |
| `patches/` | Stdlib unified-diff parser/applier and the patch policy (paths, protected files, size limits, dry run) | `unidiff.py`, `policy.py` |
| `testing/` | Allow-listed `python -m pytest` commands, result classification, the runner that ships a workspace to the sandbox | `commands.py`, `runner.py` |
| `sandbox/` | Docker sandbox (`--network none`, non-root, read-only root, limits, no mounts) and the in-container stdlib harness | `docker_runner.py`, `harness/harness.py` |
| `workflows/` | Explicit state machine and the pipeline that drives a run | `state.py`, `pipeline.py` |
| `tracing/` | Ordered, timestamped, redacted trace events | `trace.py` |
| `storage/` | SQLAlchemy/SQLite run store and review decisions | `db.py` |
| `evaluation/` | Benchmark loading (agent-visible vs evaluator-only data), deterministic fixture preparation, reference oracle, metrics, experiment runner, report tables, SWE-bench Lite retrieval track (pinned download, shallow fetch, gold labels from the upstream fix) | `benchmark.py`, `prepare.py`, `experiment.py`, `metrics.py`, `swebench.py` |
| `api/` | FastAPI v1 (read endpoints, run creation and review in local mode only) | `app.py`, `schemas.py` |
| `app/` (repo root) | Streamlit dashboard (Overview, Issue Investigation, Benchmark Results, Real-world (SWE-bench), Methodology & Security). Pages live in `app/views/`, not `pages/`, so Streamlit's legacy auto-discovery cannot bypass `app.py` on deep links | `app/app.py`, `app/views/*` |

## What uses a model and what does not

| Step | Model? |
|---|---|
| Ingestion, indexing, retrieval, planning (fixed template) | No |
| Template search repair | No: AST-located operator and constant mutations, each checked by running tests in the sandbox |
| `LLMPatchAgent` (only if `REPOPILOT_PROVIDER` is set) | Yes: one agent, at most 12 tool calls, read-only tools (`search_code`, `read_file`, `list_symbols`) plus `propose_patch`, `request_clarification` and `give_up` |
| Patch validation, test execution, metrics | No |
| Review decision | A person |

No model provider was configured in this project's environment. **Every recorded run and benchmark number comes from the deterministic strategy.** The LLM agent is covered by tests that use a scripted test double only.

## Run lifecycle (state machine)

`created → preparing → retrieving → planning → reproducing → patching → validating → testing → awaiting_review → accepted | rejected | changes_requested`

Terminal stops: `needs_clarification`, `could_not_reproduce`, `no_patch`, `failed`. The allowed transitions are a table in `workflows/state.py`, and any other transition raises `InvalidTransition`. After a validation or test failure the run may make **one** revision (`Limits.max_revisions = 1`).

Outcomes recorded per run: `patch_ready_for_review`, `needs_clarification`, `could_not_reproduce`, `no_patch_found`, `patch_invalid`, `patch_failed_tests`, `environment_error`, `error`.

## Retrieval: the symbol-aware ranker

Each symbol and file collects weighted signals. Each signal adds a human-readable reason:

- BM25 lexical match of issue prose against symbol chunks (name, qualname, signature, docstring and body; identifiers split on `_` and case).
- Exact mentions of a symbol name in the issue, with lower weight for names that appear only in reproduction steps.
- Dotted paths and module mentions, traceback frames (`File "...", line N, in f`), and `has no attribute 'x'`, which boosts callers of `x`.
- Imports of the reproduction test, parsed with `ast`.
- A one-hop callee boost, applied at most once per callee.

Weights were tuned on the development split only and then frozen.

## Template search repair (offline strategy)

1. Take the top 3 retrieved files and their ranked functions, in rank order.
2. Generate single-edit mutants per function: comparison operators, boolean operators, arithmetic operators, integer constants ±1, and removal of `not`. At most 80 candidates.
3. Send all candidates to **one** sandbox container. The harness applies each candidate to a fresh copy, runs the reproduction test and then the regression suite, and stops at the first candidate that passes both.
4. The passing diff goes through the same validation and sandboxed test run as any other strategy.

Better ranking means the faulty function is tried earlier, so fewer candidates need evaluating. This is the measured difference between the two configurations. The strategy cannot add new code, so many bug types are out of reach by design.

## Data and storage

- Runs: `.data/repopilot.sqlite3` (local mode). Recorded showcase runs: `reports/runs/*.json`, read-only, used by the public demo.
- Benchmark repositories are built deterministically into `.data/repos/` by `scripts/prepare_samples.py`. Each case is an orphan commit on `case/<ID>`, so `git log` reveals nothing about the bug.
- Experiments: `reports/results/<experiment_id>.json` and `latest.json`, with Markdown tables generated locally into `latest_tables.md` (not committed).
