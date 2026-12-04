"""RepoPilot HTTP API.

Local mode: read endpoints + run creation (approved sample cases only, through the
sandboxed pipeline) + local review decisions. Optional token: set
REPOPILOT_API_TOKEN and send it as `X-API-Token` on write requests.
Public mode (REPOPILOT_MODE=public): read-only, recorded runs only; every write
endpoint returns 403.
"""

from __future__ import annotations

import hmac
import os
import threading
from typing import List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .. import __version__
from ..config import Settings, get_settings
from ..evaluation.benchmark import BenchmarkError, get_case, load_cases, load_manifest
from ..sandbox.docker_runner import DockerSandbox
from ..service import ExecutionDisabled, provider_status, recorded_runs, run_case
from ..storage.db import ReviewNotAllowed, RunStore
from .schemas import (API_VERSION, HealthOut, IssueOut, ReviewIn, RunCreate, RunSummaryOut,
                      SampleRepositoryOut)

_run_lock = threading.Lock()


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="RepoPilot API", version=__version__,
                  description="Evidence-driven repository investigation and patch review. "
                              f"Mode: **{settings.mode}**. Public mode is read-only.")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])
    store = None if settings.is_public else RunStore(settings.db_path)

    def require_write(x_api_token: Optional[str] = Header(default=None)):
        if settings.is_public:
            raise HTTPException(403, "public demo mode is read-only; run RepoPilot locally to execute")
        token = os.environ.get("REPOPILOT_API_TOKEN")
        if token and not (x_api_token and hmac.compare_digest(x_api_token, token)):
            raise HTTPException(401, "missing or invalid X-API-Token")

    def load_run(run_id: str) -> dict:
        for r in recorded_runs():
            if r["run_id"] == run_id:
                return r
        if store is not None:
            rec = store.get(run_id)
            if rec:
                return rec
        raise HTTPException(404, f"run {run_id} not found")

    def summary(r: dict) -> RunSummaryOut:
        return RunSummaryOut(run_id=r["run_id"], case_id=r.get("case_id"), status=r["status"], outcome=r.get("outcome"),
                             strategy=r["strategy"]["name"] if isinstance(r["strategy"], dict) else r["strategy"],
                             retriever=r["retriever"], execution_mode=r["execution_mode"],
                             recorded=bool(r.get("recorded")), created_at=r["created_at"])

    @app.get(f"/api/{API_VERSION}/health", response_model=HealthOut)
    def health():
        sandbox = {"checked": False, "note": "not used in public mode"} if settings.is_public else \
            {"checked": True, **DockerSandbox(settings.sandbox).status()}
        return HealthOut(status="ok", api_version=API_VERSION, app_version=__version__, mode=settings.mode,
                         execution_enabled=not settings.is_public and sandbox.get("available", False),
                         sandbox=sandbox, model_provider=provider_status(settings))

    @app.get(f"/api/{API_VERSION}/sample-repositories", response_model=List[SampleRepositoryOut])
    def sample_repositories():
        cases = load_cases()
        return [SampleRepositoryOut(name=r["name"], prepared=(settings.repos_dir / r["name"] / ".git").exists(),
                                    cases=[c.case_id for c in cases if c.repository == r["name"]])
                for r in load_manifest()["repositories"]]

    def issue_out(c, full: bool) -> IssueOut:
        i = c.issue
        return IssueOut(case_id=c.case_id, repository=c.repository, split=c.split, title=i["title"], body=i["body"],
                        reproduction_steps=i.get("reproduction_steps", []),
                        expected_behavior=i.get("expected_behavior", ""), has_reproduction_test=bool(c.repro_test),
                        reproduction_test=c.repro_test if full else None)

    @app.get(f"/api/{API_VERSION}/issues", response_model=List[IssueOut])
    def issues():
        return [issue_out(c, False) for c in load_cases()]

    @app.get(f"/api/{API_VERSION}/issues/{{case_id}}", response_model=IssueOut)
    def issue(case_id: str):
        try:
            return issue_out(get_case(case_id), True)
        except BenchmarkError:
            raise HTTPException(404, f"issue {case_id} not found")

    @app.get(f"/api/{API_VERSION}/runs", response_model=List[RunSummaryOut])
    def runs():
        out = [summary(r) for r in recorded_runs()]
        if store is not None:
            out += [RunSummaryOut(**row, recorded=False) for row in store.list(200)]
        return sorted(out, key=lambda r: r.created_at, reverse=True)

    @app.post(f"/api/{API_VERSION}/runs", response_model=dict, status_code=201, dependencies=[Depends(require_write)])
    def create_run(body: RunCreate):
        try:
            get_case(body.case_id)
        except BenchmarkError:
            raise HTTPException(404, f"issue {body.case_id} not found")
        if not _run_lock.acquire(blocking=False):
            raise HTTPException(429, "another run is in progress; try again shortly")
        try:
            rec = run_case(body.case_id, body.strategy, body.retriever, settings, store)
        except ExecutionDisabled as exc:
            raise HTTPException(403, str(exc))
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(400, str(exc))
        finally:
            _run_lock.release()
        return {"run_id": rec["run_id"], "status": rec["status"], "outcome": rec["outcome"]}

    @app.get(f"/api/{API_VERSION}/runs/{{run_id}}")
    def get_run(run_id: str):
        return load_run(run_id)

    @app.get(f"/api/{API_VERSION}/runs/{{run_id}}/trace")
    def get_trace(run_id: str):
        r = load_run(run_id)
        return {"run_id": run_id, "events": r["trace"]}

    @app.get(f"/api/{API_VERSION}/runs/{{run_id}}/patch")
    def get_patch(run_id: str):
        r = load_run(run_id)
        p = r.get("patch", {})
        return {"run_id": run_id, "diff": p.get("diff", ""), "files": p.get("files", []),
                "validation": p.get("validation"), "attempts": p.get("attempts", []),
                "base_commit": r["repository"].get("base_commit"), "merged": False}

    @app.get(f"/api/{API_VERSION}/runs/{{run_id}}/tests")
    def get_tests(run_id: str):
        r = load_run(run_id)
        return {"run_id": run_id, "before_patch": r.get("reproduction", []), "after_patch": r.get("tests_after", [])}

    @app.post(f"/api/{API_VERSION}/runs/{{run_id}}/review", dependencies=[Depends(require_write)])
    def review(run_id: str, body: ReviewIn):
        if any(r["run_id"] == run_id for r in recorded_runs()):
            raise HTTPException(403, "recorded runs are read-only")
        try:
            rec = store.add_review(run_id, body.decision, body.reviewer, body.comment)
        except KeyError:
            raise HTTPException(404, f"run {run_id} not found")
        except ReviewNotAllowed as exc:
            raise HTTPException(409, str(exc))
        return {"run_id": run_id, "status": rec["status"], "review": rec["review"],
                "note": "Decision recorded locally. Nothing was merged, pushed or deployed."}

    return app


app = create_app()
