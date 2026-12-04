# Verification Report

What was actually executed, and what was not. Development host: Windows 11, Python 3.11.9, Git 2.54, Docker 29.9.3 (Linux engine). CI: GitHub-hosted Ubuntu runners.

## Verified

| # | Check | How | Result |
|---|---|---|---|
| 1 | Full test suite | `python -m pytest -v` | **188 passed**, 0 failed, 0 skipped (179 without Docker + 9 real-Docker tests) |
| 2 | Continuous integration | `.github/workflows/ci.yml` on push to `main` | All 3 jobs passed: unit tests, Docker sandbox + end-to-end, public demo image build + read-only smoke test |
| 3 | Fresh clone | `git clone` → `python -m pytest -q`, fixtures rebuilt from scratch | All tests pass (no local `.data/` needed) |
| 4 | Sandbox isolation in real containers | `tests/test_sandbox_docker.py` | uid 10001, network unreachable, host env secret invisible, no `docker.sock`, read-only root, timeout killed in < 30 s, output redacted |
| 5 | End-to-end pipeline | `test_end_to_end_patch_ready_for_review`, `test_end_to_end_clarification` | IK-004 → reproduction failed → patch → tests passed → awaiting review → accepted. TB-005 → clarification. |
| 6 | Live local API with the real sandbox | `scripts/run_api.py` + HTTP calls | TK-002 run → `patch_ready_for_review`, `merged: false`, review accepted, second review **409**, extra field **422** |
| 7 | Synthetic benchmark | `python scripts/run_benchmark.py --export-runs` | `exp-20261204T141544Z`: oracle 16/16, 0 environment failures out of 32 runs |
| 8 | Benchmark determinism | prepare twice, compare commit hashes | identical (`test_prepare_is_deterministic`) |
| 9 | SWE-bench Lite retrieval track | `python scripts/run_swebench_retrieval.py` | `swe-20261204T162006Z`: 36/36 cases completed, all gold files indexed, pinned dataset SHA-256 verified |
| 10 | No benchmark leakage | leakage tests over all 16 synthetic cases and the SWE-bench case loader; API never serves labels | passed |
| 11 | Public demo image | `docker build` then run with `--read-only --cap-drop ALL` | Health 200, non-root, `REPOPILOT_MODE=public`. All 5 pages render, including when opened by direct URL; public badge shown; no execution controls. |
| 12 | Dashboard visual check | `python scripts/capture_screenshots.py` (Playwright) | All pages inspected at 1440 px and 420 px; fails on in-page app errors or a missing app shell |
| 13 | Public deployment | https://repopilot-demo.streamlit.app/ opened in a browser (Playwright), every page by direct link | All 5 pages render; "Public demo · read-only" badge; no run controls; 0 app errors |
| 14 | Secret scan before publishing | grep for token shapes, `.env` files, personal paths | Only fake test tokens (in redaction tests). No `.env` files. |

## Not verified (and why)

| Item | Status |
|---|---|
| LLM agent with a real model | **Not run.** No model credentials were available. Tested only with a scripted test double. No LLM numbers exist. |
| Anthropic / OpenAI-compatible providers against live endpoints | Not run (see above). |
| Repair on real repositories | Not evaluated. Retrieval was evaluated on 36 SWE-bench Lite issues; no patches were generated or graded there. |
| SWE-bench resolve rate | **Not measured.** Its per-project test environments cannot run in the offline sandbox. |
| macOS host | Not tried. Linux is covered by CI; Windows by local development. |
| Security against a determined attacker | Not claimed. No penetration testing. Docker shares the host kernel. |

## Known issues

- `fastapi.testclient` emits a Starlette deprecation warning about `httpx`. It is filtered in `pyproject.toml` and does not affect behaviour.
- Timings in the benchmarks are single-run measurements from one laptop.
