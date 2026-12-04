import json
from dataclasses import fields

import pytest

from repopilot.evaluation.benchmark import get_case, load_cases
from repopilot.indexing.index import RepoIndex, split_identifiers
from repopilot.indexing.python_ast import analyze_python, is_test_path, module_name_for
from repopilot.repositories.ingest import inspect_repository
from repopilot.repositories.workspace import WorkspaceManager
from repopilot.retrieval.base import IssueInput
from repopilot.retrieval.baseline import KeywordBaselineRetriever
from repopilot.retrieval.symbol_aware import SymbolAwareRetriever


def test_analyze_python_symbols_and_imports():
    src = ("import os\nfrom .util import helper\n\n\nclass Cart:\n    def total(self):\n        return helper(1)\n\n\n"
           "async def fetch():\n    pass\n")
    info = analyze_python("shop/cart.py", src)
    kinds = {s.qualname: s.kind for s in info.symbols}
    assert kinds == {"Cart": "class", "Cart.total": "method", "fetch": "async_function"}
    assert "helper" in next(s for s in info.symbols if s.qualname == "Cart.total").calls
    assert any(i.module == "shop.util" for i in info.imports)


def test_analyze_python_tolerates_syntax_errors_and_empty_files():
    assert analyze_python("bad.py", "def broken(:\n").parse_error
    assert analyze_python("empty.py", "").symbols == []


def test_module_names_and_test_detection():
    assert module_name_for("pkg/sub/mod.py") == "pkg.sub.mod"
    assert module_name_for("pkg/__init__.py") == "pkg"
    assert is_test_path("tests/test_x.py") and is_test_path("pkg/x_test.py") and not is_test_path("pkg/x.py")


def test_split_identifiers():
    out = split_identifiers("is_overdue InvoiceTotal")
    for term in ("is", "overdue", "invoice", "total"):
        assert term in out.lower().split()


def test_index_build_links_tests_and_callers(tiny_repo):
    root, sha = tiny_repo
    snap = inspect_repository(root, sha)
    idx = RepoIndex.build(root, [f.path for f in snap.included])
    st = idx.stats()
    assert st["python_modules"] >= 4 and st["test_modules"] == 1
    assert "tests/test_ops.py" in idx.tests_for_source["calc/ops.py"]
    assert any("total" in sid for sid in idx.callers["add"])
    hits = idx.fts_search(["adult"], limit=5)
    assert hits and hits[0][0].path == "calc/ops.py"


def test_symbol_retriever_explains_rankings(tiny_repo):
    root, sha = tiny_repo
    idx = RepoIndex.build(root, [f.path for f in inspect_repository(root, sha).included])
    issue = IssueInput(case_id=None, title="is_adult wrong at 18", body="`is_adult(18)` returns False; 18 is an adult.",
                       reproduction_steps=[], expected_behavior="", reproduction_test=None)
    res = SymbolAwareRetriever().retrieve(idx, issue)
    assert res.files[0].path == "calc/ops.py" and res.files[0].reasons
    assert res.symbols[0].qualname == "is_adult"
    assert res.context and res.context_chars <= 24_000
    assert res.approx_tokens == res.context_chars // 4


def test_baseline_retriever_returns_whole_files(tiny_repo):
    root, sha = tiny_repo
    idx = RepoIndex.build(root, [f.path for f in inspect_repository(root, sha).included])
    issue = IssueInput(None, "is_adult bug", "is_adult returns the wrong answer", [], "", None)
    res = KeywordBaselineRetriever().retrieve(idx, issue)
    assert res.files[0].path == "calc/ops.py" and res.symbols == []


# --------------------------------------------------------------- leakage checks
EVAL_ONLY_KEYS = {"relevant_files", "relevant_symbols", "bug_injection", "expected_outcome", "hidden_test"}


@pytest.mark.parametrize("case", load_cases(), ids=lambda c: c.case_id)
def test_agent_issue_contains_no_evaluator_data(case):
    blob = json.dumps(case.agent_issue().to_dict())
    for key in EVAL_ONLY_KEYS:
        assert key not in blob
    hidden = case.hidden_test()
    if hidden:
        assert hidden.strip() not in blob
    ev = case.load_eval()
    for inj in ev["bug_injection"]:
        # the bug-injection edit itself (buggy -> correct mapping) is never given to the system
        assert json.dumps(inj) not in blob


def test_agent_visible_case_files_only():
    case = get_case("IK-004")
    assert {f.name for f in case.case_dir.iterdir() if f.is_file()} <= {"issue.json", "repro_test.py"}
    assert (case.case_dir / "eval" / "eval.json").exists()


def test_retrieval_on_benchmark_case_finds_gold_file(prepared):
    s, lock = prepared
    case = get_case("IK-004")
    repo = s.repos_dir / case.repository
    base = lock["cases"]["IK-004"]["base_commit"]
    snap = inspect_repository(repo, base)
    wm = WorkspaceManager(s.workspaces_dir)
    ws = wm.create(repo, base, "run-retr-ik004")
    try:
        idx = RepoIndex.build(ws.path, [f.path for f in snap.included])
        res = SymbolAwareRetriever().retrieve(idx, case.agent_issue())
        assert res.top_paths(1) == case.load_eval()["relevant_files"][:1]
    finally:
        wm.cleanup(ws)


def test_issue_input_fields_are_agent_visible_only():
    names = {f.name for f in fields(IssueInput)}
    assert names == {"case_id", "title", "body", "reproduction_steps", "expected_behavior", "reproduction_test"}
