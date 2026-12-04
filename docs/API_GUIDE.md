# API Guide (v1)

Start locally (binds to 127.0.0.1):

```powershell
python scripts/run_api.py            # http://127.0.0.1:8000/docs  (OpenAPI UI)
```

Modes:
- `REPOPILOT_MODE=local` (default). Reads, run creation and review are allowed. Runs only for approved sample cases, and only through the sandbox.
- `REPOPILOT_MODE=public`. Read-only, recorded runs only. **Every write returns 403.** An unknown mode value is treated as `public`.

Optional write protection in local mode: set `REPOPILOT_API_TOKEN` and send it as the `X-API-Token` header. Without a valid token, write calls return 401.

## Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/health` | Mode, whether execution is enabled, sandbox status, model provider status |
| GET | `/api/v1/sample-repositories` | Fixture repositories, whether they are prepared, and their case ids |
| GET | `/api/v1/issues` | All benchmark issues (agent-visible fields only, no repro test body) |
| GET | `/api/v1/issues/{case_id}` | One issue including its reproduction test. Evaluator labels are never served. |
| GET | `/api/v1/runs` | Recorded runs plus local runs, newest first |
| POST | `/api/v1/runs` | Start a run (local mode). Body: `{"case_id": "IK-004", "strategy": "template_search", "retriever": "repopilot_symbol_aware"}` |
| GET | `/api/v1/runs/{run_id}` | Full run record |
| GET | `/api/v1/runs/{run_id}/trace` | Ordered trace events |
| GET | `/api/v1/runs/{run_id}/patch` | Diff, files, validation, attempts, base commit, `merged: false` |
| GET | `/api/v1/runs/{run_id}/tests` | Before-patch and after-patch test results |
| POST | `/api/v1/runs/{run_id}/review` | Record a decision: `{"decision": "accept" \| "reject" \| "request_changes", "reviewer": "name", "comment": "..."}` |

`strategy` is `template_search` or `llm_agent`. `llm_agent` needs `REPOPILOT_PROVIDER` to be set. `retriever` is `repopilot_symbol_aware` or `keyword_baseline`.

## Status codes

| Code | When |
|---|---|
| 201 | Run created. The response includes `run_id`, `status` and `outcome`; the run executes synchronously. |
| 400 | Strategy cannot be built (for example `llm_agent` without a provider), or sample repos are not prepared |
| 401 | Token required and missing or wrong |
| 403 | Public mode, or an attempt to review a recorded (read-only) run |
| 404 | Unknown issue or run |
| 409 | Review not allowed in the run's current state (for example after `accepted`, or on `needs_clarification`) |
| 422 | Schema violation. Extra fields are forbidden and `case_id` must match `^[A-Z]{2}-\d{3}$`. |
| 429 | Another run is in progress |

## Examples (PowerShell)

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
$run = Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/v1/runs -ContentType 'application/json' -Body '{"case_id":"IK-004"}'
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/runs/$($run.run_id)/patch"
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/api/v1/runs/$($run.run_id)/review" -ContentType 'application/json' -Body '{"decision":"accept","reviewer":"me"}'
```

A review decision only updates the stored run. The response says: "Decision recorded locally. Nothing was merged, pushed or deployed."
