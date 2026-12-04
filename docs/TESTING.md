# Testing

```powershell
python -m pytest -q                    # everything (needs Docker + sandbox image for 9 tests)
python -m pytest -q -m "not docker"    # no Docker needed
python -m pytest -q -m docker          # only real-sandbox tests
```

Build the sandbox image first for Docker tests: `python scripts/build_sandbox.py`. Docker-marked tests skip themselves (they do not fail) when Docker or the image is missing. No test calls a paid model API. The LLM agent is driven by `ScriptedProvider`, a test double.

## Suites

| File | What it covers |
|---|---|
| `test_security_utils.py` | Path normalisation (absolute, drive, backslash, `..`, empty segments, `.git`, NUL), `safe_join`, secret redaction (token shapes, PEM, assignments, env values), fail-closed mode |
| `test_repositories.py` | Ingestion exclusions (secrets, binaries, size and file limits), bad commits, approved-root registry, worktree isolation (original untouched), reset, cleanup, duplicate and invalid ids, worktree inside repo rejected |
| `test_indexing_retrieval.py` | AST symbols, imports, calls, syntax errors, empty files, test↔source links, callers, FTS5, both retrievers with reasons, **no evaluator data in the agent-visible issue for all 16 cases**, gold file ranked first on a prepared benchmark repo |
| `test_patches.py` | Diff round-trip, CRLF preservation, context mismatch, garbage input, dry-run validation, protected files, traversal, new and non-`.py` files, size limits, renames |
| `test_execution_policy.py` | pytest-only argv, target allowlist (flags, shell metacharacters, traversal, missing paths), timeouts, result classification (passed, failed, no tests, timeout, error), no host execution without a sandbox, tarball contents, docker isolation flags, harness argv validation, unsafe archive members |
| `test_workflow_agents.py` | State machine (legal and illegal transitions, review only after tests), LLM agent tool loop, path traversal through a tool, invalid JSON recovery, provider failure, tool-call budget, clarification, protected-file patch with one revision, failing tests, could-not-reproduce, environment error, redaction in traces, review lifecycle and invalid review states |
| `test_benchmark_metrics.py` | Manifest validity, split separation, the reference patch restores the clean fixture **for every case**, deterministic preparation, injection uniqueness, metric arithmetic and denominators, mutation candidates, published results match the manifest version |
| `test_api.py` | Health, public-mode 403 on all writes, issue endpoints never expose labels, recorded-run endpoints, 404s, 422 schema violations, recorded runs not reviewable, optional token (401), CORS GET-only |
| `test_swebench.py` | SWE-bench track, offline: manifest validity and 12×3 stratification, deterministic order-independent selection, diff parsing by hunk counts (a removed `----` line is content, not a header), innermost enclosing symbols, **agent issue contains only the problem statement (no hints, tests or patch)**, unsafe repo names rejected (`../x`), dataset hash mismatch rejected and not cached, workspace ids valid for all 36 cases |
| `test_ui.py` | Streamlit AppTest: all 5 pages render without exceptions in public mode, no run buttons in public mode, benchmark caveat and denominators shown, real-world page states "retrieval only" and "no tuning" |
| `test_sandbox_docker.py` (`docker`) | Real containers: pass, fail, no tests collected, timeout kill, **uid 10001 / network unreachable / host secret not visible / no docker.sock / read-only root**, output redaction, candidate search stops at the first pass, **end-to-end IK-004 → patch ready for review → accepted**, end-to-end TB-005 → clarification |

## Latest results

See `reports/VERIFICATION_REPORT.md`. Summary: **188 passed** (179 without Docker plus 9 Docker), Windows 11, Python 3.11.9, Docker 29.9.3.

## CI

`.github/workflows/ci.yml` has three jobs:
- **unit**: non-Docker tests and manifest validation.
- **sandbox**: builds the sandbox image and runs Docker-marked tests on `ubuntu-latest`.
- **demo-image**: builds the public demo image and smoke-tests health and public mode with a read-only filesystem.

**The workflow has not run yet.** The repository has not been pushed to GitHub, so CI status is unverified.
