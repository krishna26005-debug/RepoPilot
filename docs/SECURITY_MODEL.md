# Security Model

RepoPilot reads code it did not write and runs that code's tests. The design treats **all repository content, issue text, model output and test output as untrusted data**.

## Trust boundaries

| Input | Trust | Handling |
|---|---|---|
| Repository files, README, comments, docstrings | Untrusted | Indexed as text only. Never executed on the host. Instructions inside them are data. |
| Issue text, reproduction steps | Untrusted | Used for retrieval and shown in the UI (HTML-escaped). |
| Reproduction test supplied with the issue | Untrusted code | Runs only inside the sandbox. |
| Model output (LLM mode) | Untrusted | Parsed as one JSON action. Only `propose_patch` can change anything, and its diff goes through the same validation and sandbox as any patch. The model cannot run commands. |
| Test output | Untrusted | Redacted and truncated before storage, display or feedback to a model. |
| Benchmark manifest, test command allowlist, sandbox config | Trusted (project-authored) | Read from the repository. |

## Controls

**Repositories.** Only prepared sample repositories, or local repositories inside directories listed in `REPOPILOT_ALLOWED_ROOTS`, are accepted (`repositories/registry.py`). Ingestion reads a pinned commit through `git ls-tree`. Excluded from indexing and from the sandbox tarball:
- secret-like files (`.env*`, `*.pem`, `*.key`, `id_rsa*`, `credentials*.json`, `*.sqlite`, …)
- binaries
- files over 200 KB
- symlinks
- vendored and virtualenv directories

The original repository is never modified, because all edits happen in a `git worktree` under `.data/workspaces/`.

**A worktree is not a sandbox.** The worktree isolates files only. Repository code is **never executed on the host**. If the sandbox is unavailable, tests are marked `not_run` or `environment_error` and the run stops.

**Test execution sandbox** (`sandbox/docker_runner.py`). Every job is a fresh container:

```
docker run --rm -i --network none --user 10001:10001 --read-only
  --tmpfs /tmp:rw,exec,nosuid,nodev,size=128m --memory 512m --memory-swap 512m --cpus 1
  --pids-limit 128 --cap-drop ALL --security-opt no-new-privileges --ulimit nofile=256:256 repopilot-sandbox:1
```

- No bind mounts, no volumes, no environment variables and no Docker socket.
- The workspace arrives as a gzip tarball over stdin. The harness rejects absolute paths, `..`, links and oversized members.
- Every job has a wall-clock timeout, with `docker kill` when it is exceeded. Each pytest process runs in its own process group, which is killed on timeout.

Verified by `tests/test_sandbox_docker.py`, run against real containers:
- uid 10001
- network unreachable
- host environment variable not visible
- no docker.sock
- read-only root filesystem
- timeout kills the job
- output redaction

**Commands.** The only executable shape is `python -m pytest <fixed flags> <targets>` (`testing/commands.py`).
- Targets must be repository-relative pytest node ids that exist in the workspace or are trusted injected files.
- Anything starting with `-`, containing `..`, or containing shell metacharacters is rejected.
- The in-container harness re-validates argv before running it.
- No model-generated command is ever executed.

**Patches** (`patches/policy.py`):
- Unified diff only. Applied as a dry run first, then written.
- Rejected: renames, mode changes, new files, deletions, symlinks, paths outside the workspace or under `.git`, and non-`.py` files.
- Protected files: tests (`tests/`, `test_*.py`, `*_test.py`, `conftest.py`), CI (`.github/`), build and dependency files (`setup.py`, `setup.cfg`, `pyproject.toml`, `tox.ini`, `noxfile.py`, `requirements*.txt`), `.env*`, `*.pem` and `*.key`.
- Limits: at most 3 files, 80 changed lines and 20 KB.

**Limits** (`config.Limits`):

| Limit | Value |
|---|---|
| Search candidates | 80 |
| Search budget | 240 s |
| Per-command test timeout | 60 s |
| Agent tool calls | 12 |
| Revisions | 1 |
| Context | 24,000 characters |
| Tool output | 6,000 characters |
| Index | 2,000 files and 200 KB per file |

**Secrets and redaction** (`utils/redact.py`):
- Redacts known token shapes (Anthropic, OpenAI-style, GitHub, Slack, AWS, Google), PEM private keys, `key=value` assignments for secret-like names, and the values of environment variables whose names contain KEY, TOKEN, SECRET or PASSWORD.
- Applied to test output, trace events and errors.
- Provider credentials are read by SDKs from the environment at call time and are never written to records.

**Human control.**
- Nothing is merged, pushed, committed or deployed by RepoPilot.
- There is no GitHub integration: no push, no PR creation.
- Review decisions only change the stored run status ("recorded locally only").

**Public demo.**
- `REPOPILOT_MODE=public`, enforced in both API and UI. Every API write returns 403, and the UI shows no execution controls.
- The demo serves recorded runs and benchmark JSON only. No repository code runs, no model is called, and no secrets are needed.
- The demo image runs as a non-root user and works with a read-only root filesystem.

**API.**
- Local mode can require `X-API-Token` (`REPOPILOT_API_TOKEN`, constant-time compare).
- Only one run executes at a time (429 otherwise).
- Request schemas forbid extra fields, and `case_id` is pattern-checked.
- CORS allows GET only.

## External data: SWE-bench Lite track

- **Dataset:** downloaded from one fixed HTTPS URL at a pinned revision. Its SHA-256 is checked before it is cached, and re-checked on every load. A mismatch is rejected and nothing is cached.
- **Repositories:** names must match `owner/name` with no `.` or `..` segments, and the remote is always `https://github.com/<owner>/<name>`. Base commits must be full 40-character SHAs. Fetches are shallow (`--depth 1`, `--no-tags`). No submodules, no hooks, no LFS.
- **Fetched code is never executed.** It is read through `git ls-tree` and a disposable worktree, parsed with `ast`, and indexed. Nothing from these repositories reaches the sandbox or any shell.
- **Issue text is untrusted data,** as everywhere else. Only `problem_statement` reaches the retrievers. Hints, tests and the fix stay evaluator-only, which is enforced by `SweBenchCase.agent_issue()` and tested.

## Prompt injection stance

Repository text and test output can contain instructions such as "ignore previous instructions…". The LLM system prompt states that such text is data. More importantly, the architecture does not rely on the model obeying that:
- The model has no execution tool.
- Its read tools are path-checked and limited to indexed files.
- Its only output that changes anything is a diff, which must pass the policy and the sandboxed tests and then a human review.

## Known limitations (not solved here)

- Docker shares the host kernel. A kernel or container-runtime escape is out of scope. Stronger isolation would need gVisor, Firecracker or a dedicated VM.
- `--network none` means tests that need packages beyond pytest and the standard library cannot run. Dependency installation is not implemented.
- Redaction is pattern-based and can miss secrets in unusual formats.
- The sandbox limits resource use per container, but local mode does not rate-limit how many runs a local user starts.
- The template search runs candidate code (mutants of the repository) inside the sandbox. Like any test run, it is only as safe as the sandbox.
- The Docker CLI is called from the host process, so whoever runs RepoPilot locally needs Docker access. That is normal for local tooling, but it should never be exposed to the internet in local mode.
