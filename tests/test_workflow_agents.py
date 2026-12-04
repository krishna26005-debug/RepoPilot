"""Workflow state machine, single LLM agent (scripted test double, no real model) and review storage.

Test execution is replaced by FakeRunner so these tests do not need Docker; the
real sandbox is covered in test_sandbox_docker.py.
"""

import json

import pytest

from repopilot.agents.llm_agent import LLMPatchAgent, parse_action
from repopilot.agents.providers.base import ProviderError
from repopilot.agents.providers.scripted import ScriptedProvider
from repopilot.agents.search_repair import TemplateSearchRepair
from repopilot.evaluation.benchmark import get_case
from repopilot.evaluation.prepare import reference_patch
from repopilot.retrieval.symbol_aware import SymbolAwareRetriever
from repopilot.storage.db import ReviewNotAllowed, RunStore
from repopilot.workflows.pipeline import Pipeline, spec_from_case
from repopilot.workflows.state import ALLOWED, InvalidTransition, RunStatus, check_transition

from .conftest import FakeRunner

S = RunStatus


# ----------------------------------------------------------------- state machine
def test_happy_path_transitions_are_allowed():
    path = [S.CREATED, S.PREPARING, S.RETRIEVING, S.PLANNING, S.REPRODUCING, S.PATCHING, S.VALIDATING, S.TESTING,
            S.AWAITING_REVIEW, S.ACCEPTED]
    for a, b in zip(path, path[1:]):
        assert check_transition(a, b) == b


@pytest.mark.parametrize("a,b", [(S.CREATED, S.TESTING), (S.PATCHING, S.AWAITING_REVIEW), (S.ACCEPTED, S.REJECTED),
                                 (S.NEEDS_CLARIFICATION, S.PATCHING), (S.REPRODUCING, S.ACCEPTED)])
def test_illegal_transitions_rejected(a, b):
    with pytest.raises(InvalidTransition):
        check_transition(a, b)


def test_review_only_after_tests():
    reachable_accept = [s for s, nxt in ALLOWED.items() if S.ACCEPTED in nxt]
    assert set(reachable_accept) == {S.AWAITING_REVIEW, S.CHANGES_REQUESTED}


# ------------------------------------------------------------------ helpers
def run(prepared, case_id, strategy, runner):
    s, lock = prepared
    case = get_case(case_id)
    spec = spec_from_case(case, lock["cases"][case_id]["base_commit"])
    return Pipeline(runner, s).run(spec, strategy, SymbolAwareRetriever()).record


def agent(responses, max_calls=12):
    return LLMPatchAgent(ScriptedProvider(responses), max_tool_calls=max_calls)


def act(**kw):
    return json.dumps(kw)


# ------------------------------------------------------------------ LLM agent
def test_parse_action_variants():
    assert parse_action('{"action": "give_up", "reason": "x"}')["action"] == "give_up"
    assert parse_action('```json\n{"action": "search_code", "query": "a"}\n```')["query"] == "a"
    assert parse_action('Sure! {"action": "give_up"} done')["action"] == "give_up"
    with pytest.raises(ValueError):
        parse_action("no json here")
    with pytest.raises(ValueError):
        parse_action('{"query": "missing action"}')


def test_agent_tools_then_patch_reaches_review(prepared):
    diff = reference_patch(get_case("IK-004"))
    a = agent([act(action="search_code", query="is_overdue"),
               act(action="read_file", path="invoicekit/dates.py", start_line=1, end_line=30),
               act(action="list_symbols", path="invoicekit/dates.py"),
               act(action="propose_patch", diff=diff, rationale="strict comparison")])
    runner = FakeRunner(before="failed", after=["passed"])
    rec = run(prepared, "IK-004", a, runner)
    assert rec["outcome"] == "patch_ready_for_review" and rec["status"] == "awaiting_review"
    assert rec["execution_mode"] == "live_model" and rec["strategy"]["agents"] == 1
    assert rec["usage"]["model_calls"] == 4
    tool_calls = [e["data"]["tool"] for e in rec["trace"] if e["kind"] == "tool_call"]
    assert tool_calls == ["search_code", "read_file", "list_symbols", "propose_patch"]
    # tool output went back to the model as data
    sent = a.provider.calls[-1]
    assert any("Tool result for read_file" in m["content"] for m in sent)
    assert [p for p, _ in runner.calls] == ["before_patch", "after_patch"]
    assert "invoicekit/dates.py" in rec["patch"]["files"]


def test_agent_read_file_rejects_traversal(prepared):
    a = agent([act(action="read_file", path="../../etc/passwd"), act(action="give_up", reason="nothing")])
    rec = run(prepared, "IK-004", a, FakeRunner())
    assert rec["outcome"] == "no_patch_found"
    assert any("error:" in m["content"] for m in a.provider.calls[-1] if m["role"] == "user")


def test_agent_recovers_from_invalid_json(prepared):
    a = agent(["not json at all", act(action="give_up", reason="cannot fix")])
    rec = run(prepared, "IK-004", a, FakeRunner())
    assert rec["outcome"] == "no_patch_found" and rec["usage"]["model_calls"] == 2


def test_provider_failure_is_recorded_not_raised(prepared):
    a = agent([ProviderError("network down")])
    rec = run(prepared, "IK-004", a, FakeRunner())
    assert rec["outcome"] == "error" and rec["status"] == "failed"
    assert "network down" in rec["outcome_detail"]


def test_tool_call_budget_enforced(prepared):
    a = agent([act(action="search_code", query="x")] * 10, max_calls=3)
    rec = run(prepared, "IK-004", a, FakeRunner())
    assert rec["outcome"] == "no_patch_found" and "budget" in rec["outcome_detail"]
    assert len(a.provider.calls) == 3


def test_agent_clarification(prepared):
    rec = run(prepared, "IK-004", agent([act(action="request_clarification", question="Which date?")]), FakeRunner())
    assert rec["outcome"] == "needs_clarification" and rec["status"] == "needs_clarification"


def test_protected_file_patch_rejected_after_one_revision(prepared):
    bad = ("--- a/tests/test_dates.py\n+++ b/tests/test_dates.py\n@@ -1,1 +1,1 @@\n-x\n+y\n")
    a = agent([act(action="propose_patch", diff=bad, rationale="edit test"),
               act(action="propose_patch", diff=bad, rationale="again")])
    rec = run(prepared, "IK-004", a, FakeRunner())
    assert rec["outcome"] == "patch_invalid"
    assert len(rec["patch"]["attempts"]) == 2
    assert any("protected" in e for e in rec["patch"]["attempts"][0]["validation"]["errors"])


def test_failing_tests_trigger_one_revision_with_feedback(prepared):
    diff = reference_patch(get_case("IK-004"))
    a = agent([act(action="propose_patch", diff=diff, rationale="r"), act(action="give_up", reason="out of ideas")])
    rec = run(prepared, "IK-004", a, FakeRunner(before="failed", after=["failed"]))
    assert rec["outcome"] == "no_patch_found"
    assert any("Your patch was not accepted" in m["content"] for m in a.provider.calls[-1])


def test_failing_tests_without_budget_are_reported(prepared):
    diff = reference_patch(get_case("IK-004"))
    a = agent([act(action="propose_patch", diff=diff, rationale="r")], max_calls=1)
    rec = run(prepared, "IK-004", a, FakeRunner(before="failed", after=["failed"]))
    assert rec["outcome"] == "patch_failed_tests" and rec["status"] == "no_patch"


# ---------------------------------------------------------- pipeline outcomes
def test_could_not_reproduce(prepared):
    rec = run(prepared, "IK-004", agent([]), FakeRunner(before="passed"))
    assert rec["outcome"] == "could_not_reproduce"


def test_environment_error_when_tests_cannot_run(prepared):
    rec = run(prepared, "IK-004", agent([]), FakeRunner(before="not_run"))
    assert rec["outcome"] == "environment_error" and rec["status"] == "failed"


def test_template_search_asks_for_clarification_without_repro(prepared):
    rec = run(prepared, "TB-005", TemplateSearchRepair(), FakeRunner())
    assert rec["outcome"] == "needs_clarification"
    assert rec["execution_mode"] == "offline_deterministic"


def test_record_is_redacted_and_bounded(prepared):
    rec = run(prepared, "IK-004", agent([act(action="give_up", reason="token=abcdef123456 leaked")]), FakeRunner())
    assert "abcdef123456" not in json.dumps(rec["trace"])
    assert rec["limitations"] and rec["sandbox"] == {"runtime": "none"}


# ------------------------------------------------------------------ review
def test_review_lifecycle(prepared, tmp_path):
    diff = reference_patch(get_case("IK-004"))
    rec = run(prepared, "IK-004", agent([act(action="propose_patch", diff=diff, rationale="r")]), FakeRunner())
    store = RunStore(tmp_path / "runs.sqlite3")
    store.save(rec)
    out = store.add_review(rec["run_id"], "request_changes", "alice", "rename var")
    assert out["status"] == "changes_requested"
    out = store.add_review(rec["run_id"], "accept", "alice")
    assert out["status"] == "accepted" and "nothing was merged" in out["review"]["history"][-1]["effect"]
    with pytest.raises(ReviewNotAllowed):
        store.add_review(rec["run_id"], "reject", "bob")
    with pytest.raises(ReviewNotAllowed):
        store.add_review(rec["run_id"], "merge", "bob")
    with pytest.raises(KeyError):
        store.add_review("run-missing", "accept", "bob")
    assert store.list()[0]["run_id"] == rec["run_id"]


def test_review_refused_for_unfinished_runs(prepared, tmp_path):
    rec = run(prepared, "IK-004", agent([act(action="request_clarification", question="?")]), FakeRunner())
    store = RunStore(tmp_path / "runs.sqlite3")
    store.save(rec)
    with pytest.raises(ReviewNotAllowed):
        store.add_review(rec["run_id"], "accept", "alice")
