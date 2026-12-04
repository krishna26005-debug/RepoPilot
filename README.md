# RepoPilot: evidence-driven repository investigation & patch review

[![CI](https://github.com/krishna26005-debug/RepoPilot/actions/workflows/ci.yml/badge.svg)](https://github.com/krishna26005-debug/RepoPilot/actions/workflows/ci.yml)

**Live demo (read-only): https://repopilot-demo.streamlit.app/** It replays recorded runs that were executed in the Docker sandbox; nothing executes on the demo server. On the free tier the app may be asleep: click "Yes, get this app back up" and wait about 30 seconds.

RepoPilot takes a **Python repository and a bug report**. It:
- finds the files and functions most likely responsible, and says **why** each one ranks where it does
- **reproduces the bug in an isolated container**
- proposes a **minimal patch**, validates it, and re-runs the tests in the container
- **stops for a human decision**, with every step recorded in a structured trace

It never merges, pushes or deploys anything.

![Issue investigation](reports/screenshots/investigate.png)

## Results at a glance

Measured on **10 held-out cases** of a **synthetic benchmark written for this project** (3 small fixture repositories). Source: [`reports/results/exp-20261204T141544Z.json`](reports/results/exp-20261204T141544Z.json).

| | Keyword baseline | RepoPilot symbol-aware |
|---|---|---|
| Retrieval MRR | 0.825 | **0.933** |
| Relevant file(s) in top 3 | 8/10 | **10/10** |
| Sandboxed candidate evaluations to first passing patch (bugs both solved) | 55 | **39** (−29%) |
| Hidden validation tests pass | 4/9 | 4/9 |
| Patches overfitting the reproduction test | 0/4 | 0/4 |
| Ambiguous issue → asked for clarification | 1/1 | 1/1 |

**No language model was used for these numbers.** Both configurations share the same deterministic repair engine (template-based AST mutation search) and differ only in retrieval. Better retrieval made the search cheaper but did not fix more bugs; see [FAILURE_ANALYSIS](reports/FAILURE_ANALYSIS.md). An LLM patch agent is implemented and unit-tested, but it was not benchmarked because no model credentials were available.

### On real GitHub issues: SWE-bench Lite sample (retrieval only)

36 real issues from 12 open-source projects (Django, scikit-learn, sympy, pytest, …), sampled by a fixed rule from [SWE-bench Lite](https://www.swebench.com/). The gold label is the file changed by the merged fix. **No tuning on these cases**, no patches, no tests run, no model. Source: [`reports/results/swe-20261204T162006Z.json`](reports/results/swe-20261204T162006Z.json).

| | Keyword baseline | RepoPilot symbol-aware |
|---|---|---|
| Retrieval MRR | 0.244 | **0.549** |
| Fixed file at rank 1 | 4/36 | **16/36** |
| Fixed file in top 3 | 10/36 | **23/36** |

Real issues are much harder than the synthetic ones. RepoPilot was worse than the baseline on 10 of 36 issues, mostly when the issue describes a symptom far from the fixed helper. See [FAILURE_ANALYSIS](reports/FAILURE_ANALYSIS.md).

![Real-world retrieval](reports/screenshots/real_world_summary.png)

## What it does

```
issue ─▶ ingest (pinned commit, secrets/binaries excluded) ─▶ git worktree ─▶ AST + FTS5 index
      ─▶ ranked files/symbols with reasons ─▶ plan ─▶ reproduce in sandbox (must FAIL)
      ─▶ patch strategy (template search │ single LLM agent) ─▶ policy validation
      ─▶ repro + regression tests in sandbox ─▶ awaiting human review ─▶ accept / reject / request changes
```

- **Explainable retrieval.** BM25 over Python AST symbol chunks, plus traceback frames, reproduction-test imports, and caller/callee links.
- **Sandboxed execution.** Every test run is a fresh Docker container: `--network none`, uid 10001, read-only root, memory/CPU/PID/time limits, no mounts, no environment variables, no Docker socket.
- **Strict patch policy.** Patches cannot touch tests, CI or dependency files, cannot add or delete files, and are limited to 3 files and 80 lines.
- **Honest evaluation.** Hidden tests are evaluator-only. Tuning used the dev split only. An oracle replay checks benchmark validity, and it caught 3 broken cases in v1.0.0, which were fixed in v1.1.0.
- **Real-world check.** A retrieval-only track on 36 pinned SWE-bench Lite issues. Upstream code is fetched at the base commit, indexed, never executed.
- **Dashboard and API.** Streamlit dashboard (overview, investigation, benchmark, real-world, methodology) and a FastAPI v1 API. A read-only **public mode** serves recorded runs only.

| Overview | Benchmark | Patch & tests |
|---|---|---|
| ![Overview](reports/screenshots/overview.png) | ![Benchmark](reports/screenshots/benchmark.png) | ![Patch](reports/screenshots/investigate_patch.png) |

## Quick start (Windows, PowerShell)

Requirements: Python 3.11, Git, and Docker Desktop (needed only to *execute* tests; the dashboard works without it).

```powershell
git clone <this-repo-url> RepoPilot
cd RepoPilot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 1. Build the deterministic sample repositories (.data/repos)
python scripts/prepare_samples.py

# 2. Build the test sandbox image (Docker Desktop must be running)
python scripts/build_sandbox.py

# 3. Dashboard  -> http://localhost:8501
python -m streamlit run app/app.py

# 4. API (optional) -> http://127.0.0.1:8000/docs
python scripts/run_api.py

# 5. Tests
python -m pytest -q                    # 188 tests; Docker tests auto-skip without Docker
python -m pytest -q -m "not docker"

# 6. Re-run the benchmark (took 3 min 21 s on the development laptop)
python scripts/run_benchmark.py --export-runs

# 7. Real-world retrieval track: downloads a pinned SWE-bench Lite file and shallow-fetches 36 commits
#    (~170 MB, ~13 min). Keep the data out of synced folders:
$env:REPOPILOT_SWEBENCH_DIR="$env:LOCALAPPDATA\RepoPilot\swebench"
python scripts/run_swebench_retrieval.py
```

Read-only demo mode, as deployed publicly: `$env:REPOPILOT_MODE="public"; python -m streamlit run app/app.py`, or `docker build -t repopilot-demo . ; docker run -p 8501:8501 repopilot-demo`.

Optional live model mode (not used for any reported result):

```powershell
pip install -r requirements-llm.txt
$env:REPOPILOT_PROVIDER="anthropic"; $env:REPOPILOT_MODEL="claude-opus-5-5"   # credentials via ANTHROPIC_API_KEY
# or a local OpenAI-compatible server, e.g. Ollama:
$env:REPOPILOT_PROVIDER="openai_compatible"; $env:REPOPILOT_MODEL="qwen2.5-coder"   # REPOPILOT_OPENAI_COMPAT_BASE_URL defaults to http://localhost:11434/v1
```

## Tech stack

Python 3.11 · FastAPI · Pydantic v2 · SQLAlchemy/SQLite (FTS5) · `ast` · Docker · pytest · Streamlit · Plotly · GitHub Actions CI.

## Documentation

| Doc | Contents |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Components, state machine, retrieval and repair internals |
| [SECURITY_MODEL](docs/SECURITY_MODEL.md) | Trust boundaries, sandbox, patch and command policy, known limits |
| [EVALUATION_METHODOLOGY](docs/EVALUATION_METHODOLOGY.md) | Benchmark design, splits, hidden tests, metrics, version history, SWE-bench track |
| [BENCHMARK_RESULTS](reports/BENCHMARK_RESULTS.md) · [FAILURE_ANALYSIS](reports/FAILURE_ANALYSIS.md) | Numbers with denominators, and why failures happened |
| [API_GUIDE](docs/API_GUIDE.md) · [TESTING](docs/TESTING.md) · [DEPLOYMENT](docs/DEPLOYMENT.md) | Endpoints, test suites, hosting steps |
| [VERIFICATION_REPORT](reports/VERIFICATION_REPORT.md) | What was actually run, and what was not |

## Limitations

- The main benchmark is synthetic, small (16 cases) and self-authored. The real-world track covers retrieval only, on 36 issues; there is no real-world repair rate.
- The offline repair strategy can only fix single operator or constant bugs. Most real bugs need new code.
- No LLM results: the agent path is tested only with a scripted test double.
- Docker shares the host kernel. Tests needing network or extra packages cannot run in the sandbox.
- No GitHub/PR integration. The public demo is read-only and replays recorded runs; live execution needs a local install with Docker.
- Passing tests is evidence, not proof of correctness. That is why every run ends at human review.

## License

MIT (see [LICENSE](LICENSE)).
