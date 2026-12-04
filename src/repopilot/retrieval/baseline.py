"""Baseline retriever: plain keyword counting over whole files (grep-like).

No AST, no identifier splitting, no import or test relationships. Context is the
top files' text from the beginning, truncated to the character budget.
"""

from __future__ import annotations

import time

from ..indexing.index import RepoIndex
from .base import ContextSnippet, IssueInput, RankedFile, RetrievalResult, keyword_terms, number_lines


class KeywordBaselineRetriever:
    name = "keyword_baseline"

    def __init__(self, top_k_files: int = 3, char_budget: int = 24_000):
        self.top_k_files = top_k_files
        self.char_budget = char_budget

    def retrieve(self, index: RepoIndex, issue: IssueInput) -> RetrievalResult:
        t0 = time.perf_counter()
        terms = keyword_terms(issue.text + "\n" + (issue.reproduction_test or ""))

        def score(path: str) -> tuple:
            text = index.files[path].lower()
            hits = {t: text.count(t) for t in terms}
            return sum(hits.values()), [t for t, n in sorted(hits.items(), key=lambda kv: -kv[1]) if n][:6]

        files, tests = [], []
        for path in index.files:
            if not path.endswith(".py"):
                continue
            total, top_terms = score(path)
            if total == 0:
                continue
            rf = RankedFile(path, float(total), reasons=[f"{total} keyword hits ({', '.join(top_terms)})"])
            (tests if path in index.modules and index.modules[path].is_test else files).append(rf)
        files.sort(key=lambda f: (-f.score, f.path))
        tests.sort(key=lambda f: (-f.score, f.path))
        for i, f in enumerate(files, 1):
            f.rank = i
        for i, f in enumerate(tests, 1):
            f.rank = i

        context, used = [], 0
        for f in files[: self.top_k_files]:
            text = index.files[f.path]
            room = self.char_budget - used
            if room <= 200:
                break
            snippet = text[:room]
            n_lines = snippet.count("\n") + 1
            context.append(ContextSnippet(f.path, 1, n_lines, "whole file (truncated to budget)",
                                          number_lines(snippet, 1)))
            used += len(context[-1].text)
        return RetrievalResult(self.name, files, [], tests[:5], context, terms, time.perf_counter() - t0)
