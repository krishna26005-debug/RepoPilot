"""SWE-bench Lite external track: offline tests (no network, no dataset download)."""

import io
import json
from collections import Counter

import pytest

from repopilot.evaluation import swebench as s

PATCH = """diff --git a/pkg/mod.py b/pkg/mod.py
--- a/pkg/mod.py
+++ b/pkg/mod.py
@@ -1,9 +1,10 @@
 import os


 class Thing:
     def keep(self):
-        return 1
+        return 2

     def grow(self):
         x = 1
+        x += 1
@@ -13,3 +14,2 @@ def tail():
     a = 1
-    a += 1
     return a
"""

DASH_PATCH = """--- a/notes.sql
+++ b/notes.sql
@@ -1,3 +1,2 @@
 select 1;
---- a SQL comment that was removed
 select 2;
"""

BASE = """import os


class Thing:
    def keep(self):
        return 1

    def grow(self):
        x = 1
        return x

def tail():
    a = 1
    a += 1
    return a
"""


def test_manifest_is_valid_and_stratified():
    assert s.validate_manifest() == []
    m = s.load_manifest()
    assert len(m["cases"]) == 36
    counts = Counter(c["repo"] for c in m["cases"])
    assert len(counts) == 12 and set(counts.values()) == {3}
    assert m["agent_visible"] == ["problem_statement"]
    assert "hints_text" in m["not_used"]


def test_selection_rule_is_deterministic_and_order_independent():
    rows = [{"repo": f"o/r{i % 3}", "instance_id": f"o__r{i % 3}-{i}"} for i in range(30)]
    a = s.select_instances(rows, 2)
    b = s.select_instances(list(reversed(rows)), 2)
    assert a == b and len(a) == 6
    assert Counter(i.rsplit("-", 1)[0] for i in a) == Counter({"o__r0": 2, "o__r1": 2, "o__r2": 2})


def test_patch_parsing_counts_hunks_and_ignores_dash_lines():
    assert s.patch_files(PATCH) == ["pkg/mod.py"]
    lines = s.changed_old_lines(PATCH)["pkg/mod.py"]
    assert 6 in lines          # `return 1` removed
    assert 9 in lines          # insertion after `x = 1` is attributed to line 9
    assert 14 in lines
    assert s.changed_old_lines(DASH_PATCH) == {"notes.sql": [2]}  # "---- ..." inside a hunk is content


def test_enclosing_symbols_are_innermost_and_unique():
    syms = s.enclosing_symbols("pkg/mod.py", BASE, [6, 9, 9, 14, 1])
    assert syms == ["Thing.keep", "Thing.grow", "tail"]


def _case(extra=None):
    row = {"instance_id": "o__r-1", "repo": "o/r", "base_commit": "a" * 40,
           "problem_statement": "Title line\r\nBody text about `foo`.\n",
           "hints_text": "SECRET_HINT_TEXT", "patch": PATCH, "test_patch": "SECRET_TEST_PATCH",
           "FAIL_TO_PASS": '["tests/test_x.py::test_secret"]'}
    row.update(extra or {})
    return s.SweBenchCase("o__r-1", "o/r", "a" * 40, row)


def test_agent_issue_is_problem_statement_only():
    case = _case()
    issue = case.agent_issue()
    assert issue.title == "Title line" and issue.body == "Body text about `foo`."
    assert issue.reproduction_test is None and issue.reproduction_steps == []
    blob = json.dumps(issue.to_dict())
    for secret in ("SECRET_HINT_TEXT", "SECRET_TEST_PATCH", "test_secret", "return 2", "pkg/mod.py"):
        assert secret not in blob


def test_case_url_points_at_upstream_pull_request():
    assert _case().url == "https://github.com/o/r/pull/1"


@pytest.mark.parametrize("bad", ["../x", "a/b/c", "a b/c", "", "a/../b"])
def test_repo_dir_rejects_unsafe_names(tmp_path, bad):
    with pytest.raises(s.SweBenchError):
        s.repo_dir(tmp_path, bad)


def test_repo_dir_layout(tmp_path):
    assert s.repo_dir(tmp_path, "psf/requests") == tmp_path / "repos" / "psf__requests"


def test_download_rejects_hash_mismatch(tmp_path, monkeypatch):
    m = {"dataset": {"name": "x/y", "revision": "b" * 40, "file": "d.parquet", "sha256": "0" * 64}}
    monkeypatch.setattr(s.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"tampered"))
    with pytest.raises(s.SweBenchError):
        s.download_dataset(m, tmp_path)
    assert not list(tmp_path.iterdir())  # nothing cached


def test_cached_dataset_is_rechecked(tmp_path):
    m = {"dataset": {"name": "x/y", "revision": "c" * 40, "file": "d.parquet", "sha256": "0" * 64}}
    (tmp_path / f"swebench_lite_{'c' * 12}.parquet").write_bytes(b"stale")
    with pytest.raises(s.SweBenchError):
        s.download_dataset(m, tmp_path)


def test_summary_pairs_formats_denominators():
    agg = {"mrr": 0.5, "all_gold_in_top1": {"num": 1, "den": 2, "rate": 0.5},
           "all_gold_in_top3": {"num": 2, "den": 2, "rate": 1.0}, "all_gold_in_top5": {"num": 2, "den": 2, "rate": 1.0},
           "symbol_hit@5": None, "mean_context_chars": 10, "median_retrieval_ms": 1.0}
    res = {"retrieval": {"keyword_baseline": {"all": agg}, "repopilot_symbol_aware": {"all": agg}}}
    rows = dict((m, (b, p)) for m, b, p in s.summary_pairs(res))
    assert rows["Gold file in top-3"] == ("2/2", "2/2")
    assert rows["Gold symbol in top-5 symbols"] == ("-", "-")


def test_workspace_ids_are_accepted_for_every_manifest_case():
    for c in s.load_manifest()["cases"]:
        wid = s.workspace_id(c["instance_id"])
        assert wid.replace("-", "").isalnum(), wid
