import pytest
from fastapi.testclient import TestClient

from repopilot.api import app as app_module
from repopilot.api.app import create_app
from repopilot.config import Settings
from repopilot.service import recorded_runs


@pytest.fixture
def public_client(tmp_path):
    return TestClient(create_app(Settings(mode="public", data_dir=tmp_path / "d")))


@pytest.fixture
def local_client(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module.DockerSandbox, "status", lambda self: {"available": False, "reason": "test"})
    return TestClient(create_app(Settings(mode="local", data_dir=tmp_path / "d")))


def test_health_public(public_client):
    r = public_client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "public" and body["execution_enabled"] is False
    assert body["model_provider"]["configured"] is False


def test_public_mode_blocks_all_writes(public_client):
    assert public_client.post("/api/v1/runs", json={"case_id": "IK-004"}).status_code == 403
    rid = recorded_runs()[0]["run_id"]
    r = public_client.post(f"/api/v1/runs/{rid}/review", json={"decision": "accept", "reviewer": "x"})
    assert r.status_code == 403


def test_issues_and_samples(public_client):
    issues = public_client.get("/api/v1/issues").json()
    assert len(issues) == 16 and all(i["reproduction_test"] is None for i in issues)
    one = public_client.get("/api/v1/issues/IK-004").json()
    assert one["has_reproduction_test"] and "def test_" in one["reproduction_test"]
    assert "relevant_files" not in str(one), "evaluator labels must never be served"
    assert public_client.get("/api/v1/issues/ZZ-999").status_code == 404
    repos = public_client.get("/api/v1/sample-repositories").json()
    assert {r["name"] for r in repos} == {"invoicekit", "taskboard", "textkit"}


def test_recorded_runs_readable(public_client):
    runs = public_client.get("/api/v1/runs").json()
    assert len(runs) == len(recorded_runs()) and all(r["recorded"] for r in runs)
    rid = next(r["run_id"] for r in runs if r["outcome"] == "patch_ready_for_review")
    assert public_client.get(f"/api/v1/runs/{rid}").json()["run_id"] == rid
    assert public_client.get(f"/api/v1/runs/{rid}/trace").json()["events"]
    patch = public_client.get(f"/api/v1/runs/{rid}/patch").json()
    assert patch["merged"] is False and patch["diff"].startswith("diff --git")
    assert public_client.get(f"/api/v1/runs/{rid}/tests").json()["after_patch"]
    assert public_client.get("/api/v1/runs/run-does-not-exist").status_code == 404


@pytest.mark.parametrize("body", [{"case_id": "ik-004"}, {"case_id": "IK-004", "strategy": "shell"},
                                  {"case_id": "IK-004", "command": "rm -rf /"}, {}])
def test_run_create_validation_422(local_client, body):
    assert local_client.post("/api/v1/runs", json=body).status_code == 422


def test_run_create_unknown_case_404(local_client):
    assert local_client.post("/api/v1/runs", json={"case_id": "ZZ-999"}).status_code == 404


def test_recorded_runs_cannot_be_reviewed(local_client):
    rid = recorded_runs()[0]["run_id"]
    r = local_client.post(f"/api/v1/runs/{rid}/review", json={"decision": "accept", "reviewer": "x"})
    assert r.status_code == 403


def test_review_validation_and_missing_run(local_client):
    assert local_client.post("/api/v1/runs/run-x/review", json={"decision": "merge", "reviewer": "x"}).status_code == 422
    assert local_client.post("/api/v1/runs/run-x/review", json={"decision": "accept", "reviewer": "x"}).status_code == 404


def test_optional_api_token(tmp_path, monkeypatch):
    monkeypatch.setenv("REPOPILOT_API_TOKEN", "local-test-token-123")
    client = TestClient(create_app(Settings(mode="local", data_dir=tmp_path / "d")))
    assert client.post("/api/v1/runs", json={"case_id": "IK-004"}).status_code == 401
    r = client.post("/api/v1/runs/run-x/review", json={"decision": "accept", "reviewer": "x"},
                    headers={"X-API-Token": "local-test-token-123"})
    assert r.status_code == 404


def test_cors_allows_get_only(public_client):
    r = public_client.options("/api/v1/runs", headers={"Origin": "http://x", "Access-Control-Request-Method": "POST"})
    assert "POST" not in r.headers.get("access-control-allow-methods", "")
