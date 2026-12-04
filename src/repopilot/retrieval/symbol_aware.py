"""RepoPilot retriever: symbol-aware ranking with several explainable signals.

Signals (weights were chosen on the development split only and then frozen):
  1. BM25 (SQLite FTS5) over symbol-level chunks with identifier splitting.
  2. Exact identifier mentions in the issue text (e.g. `is_overdue`).
  3. Explicit file paths / dotted module paths mentioned in the issue.
  4. Python traceback frames in the issue text.
  5. Imports and calls inside the user-supplied reproduction test (parsed with
     `ast`, never executed).
  6. One-hop call-graph expansion from strongly matched symbols (name-based).
Candidate tests come from test<->source links built at index time.

Every score contribution is recorded as a human-readable reason.
"""

from __future__ import annotations

import ast
import re
import time
from collections import defaultdict
from typing import Dict, List, Set

from ..indexing.index import RepoIndex, split_identifiers
from .base import (STOPWORDS, ContextSnippet, IssueInput, RankedFile, RankedSymbol, RetrievalResult,
                   number_lines)

W_BM25 = 1.0
W_MENTION = 0.8          # identifier named in prose
W_ENTRY_MENTION = 0.4    # dotted call path in the issue (usually an entry point, not the fault)
W_PATH = 1.0
W_ENTRY_PATH = 0.2
W_TRACEBACK = 1.0
W_REPRO_SYMBOL = 0.4     # symbols the reproduction test calls are entry points...
W_REPRO_MODULE = 0.1
W_CALLEE = 0.5           # ...so score also flows one hop down the call graph
W_ATTR_CALLER = 0.6
FILE_SECOND_WEIGHT = 0.25

_PATH_RE = re.compile(r"[\w./-]+\.py")
_DOTTED_RE = re.compile(r"\b[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*){1,5}\b")
_TB_RE = re.compile(r'File "([^"]+)", line (\d+), in (\w+)')
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_ATTR_RE = re.compile(r"has no attribute '(\w+)'")


class SymbolAwareRetriever:
    name = "repopilot_symbol_aware"

    def __init__(self, top_k_files: int = 3, max_symbols: int = 12, char_budget: int = 24_000):
        self.top_k_files = top_k_files
        self.max_symbols = max_symbols
        self.char_budget = char_budget

    # ------------------------------------------------------------------ main
    def retrieve(self, index: RepoIndex, issue: IssueInput) -> RetrievalResult:
        t0 = time.perf_counter()
        sym_score: Dict[str, float] = defaultdict(float)
        sym_reasons: Dict[str, List[str]] = defaultdict(list)
        file_bonus: Dict[str, float] = defaultdict(float)
        file_reasons: Dict[str, List[str]] = defaultdict(list)
        sources = set(index.source_paths())
        by_id = {s.id: s for s in index.symbols}

        def add_sym(sid: str, w: float, reason: str):
            if sid in by_id and by_id[sid].path in sources:
                sym_score[sid] += w
                if reason not in sym_reasons[sid]:
                    sym_reasons[sid].append(reason)

        def add_file(path: str, w: float, reason: str):
            if path in sources:
                file_bonus[path] += w
                if reason not in file_reasons[path]:
                    file_reasons[path].append(reason)

        text = issue.text
        # 1. BM25 over chunks
        terms = [t for t in split_identifiers(text + "\n" + (issue.reproduction_test or "")).split()
                 if t not in STOPWORDS and len(t) >= 2]
        terms = sorted(set(terms))
        hits = index.fts_search(terms, limit=60)
        best = max((s for _, s in hits), default=0.0) or 1.0
        for chunk, s in hits:
            if chunk.path not in sources:
                continue
            norm = s / best
            if chunk.symbol_id:
                add_sym(chunk.symbol_id, W_BM25 * norm, f"lexical match (BM25 {norm:.2f})")
            else:
                add_file(chunk.path, 0.5 * W_BM25 * norm, f"module-level lexical match (BM25 {norm:.2f})")

        # 2. exact identifier mentions: prose (title/body/expected) vs reproduction steps (entry points)
        def identifiers(t: str) -> Set[str]:
            found = {m for m in _IDENT_RE.findall(t) if "_" in m or any(c.isupper() for c in m[1:])}
            return found | set(re.findall(r"`([A-Za-z_]\w*)\s*\(?", t))

        missing_attrs = set(_ATTR_RE.findall(text))
        prose_ids = identifiers(issue.prose) - missing_attrs
        step_ids = identifiers("\n".join(issue.reproduction_steps)) - prose_ids - missing_attrs
        for name in prose_ids:
            for sym in index.symbols_named(name):
                add_sym(sym.id, W_MENTION, f"`{name}` is named in the issue")
        for name in step_ids:
            for sym in index.symbols_named(name):
                add_sym(sym.id, W_ENTRY_MENTION, f"`{name}` appears in the reproduction steps")
        # 2b. "... has no attribute 'x'": the fault is usually near a CALLER of x, not its definition
        for attr in missing_attrs:
            for caller in sorted(index.callers.get(attr, ())):
                add_sym(caller, W_ATTR_CALLER, f"calls `.{attr}()` (AttributeError in the issue)")

        # 3. file paths and dotted module paths
        for p in _PATH_RE.findall(text):
            p = p.lstrip("./")
            for path in sources:
                if path == p or path.endswith("/" + p):
                    add_file(path, W_PATH, "file path mentioned in the issue")
        for dotted in _DOTTED_RE.findall(text):
            path = index.resolve_module(dotted)
            if path and dotted.rsplit(".", 1)[-1] not in prose_ids | step_ids:
                add_file(path, W_ENTRY_PATH, f"module `{dotted}` mentioned in the issue")
                tail = dotted.rsplit(".", 1)[-1]
                for sym in index.symbols_named(tail):
                    if sym.path == path:
                        add_sym(sym.id, W_ENTRY_MENTION, f"`{dotted}` mentioned in the issue")

        # 4. traceback frames
        for fpath, line, func in _TB_RE.findall(text):
            norm = fpath.replace("\\", "/")
            for path in sources:
                if norm.endswith(path):
                    add_file(path, W_TRACEBACK, f"traceback frame (line {line})")
                    for sym in index.symbols_named(func):
                        if sym.path == path:
                            add_sym(sym.id, W_TRACEBACK, f"traceback frame in `{func}`")

        # 5. reproduction test imports and calls
        repro_symbols: Set[str] = set()
        if issue.reproduction_test:
            for module, name in _repro_imports(issue.reproduction_test):
                path = index.resolve_module(f"{module}.{name}" if name else module)
                if not path:
                    continue
                add_file(path, W_REPRO_MODULE, f"imported by the reproduction test ({module})")
                if name:
                    for sym in index.symbols_named(name):
                        if sym.path == path:
                            add_sym(sym.id, W_REPRO_SYMBOL, "called/imported by the reproduction test")
                            repro_symbols.add(sym.id)

        # 6. one-hop callee expansion from strong symbols
        strong = set(repro_symbols) | {sid for sid, s in sym_score.items() if s >= 0.8}
        boosted: Set[str] = set()  # a callee is boosted once, however many strong callers it has
        for sid in sorted(strong):
            sym = by_id.get(sid)
            if not sym:
                continue
            for callee in sym.calls:
                for target in index.symbols_named(callee):
                    if target.id == sid:
                        continue
                    if target.id in boosted:
                        if target.id in sym_reasons and len(sym_reasons[target.id]) < 6:
                            sym_reasons[target.id].append(f"called by `{sym.qualname}`")
                        continue
                    boosted.add(target.id)
                    add_sym(target.id, W_CALLEE, f"called by `{sym.qualname}`")

        # ---------------------------------------------------------- ranking
        symbols = sorted(
            (RankedSymbol(sid, by_id[sid].path, by_id[sid].qualname, by_id[sid].kind, by_id[sid].start_line,
                          by_id[sid].end_line, round(score, 4), sym_reasons[sid])
             for sid, score in sym_score.items()),
            key=lambda r: (-r.score, r.path, r.start_line))
        per_file: Dict[str, List[float]] = defaultdict(list)
        for rs in symbols:
            per_file[rs.path].append(rs.score)
        files = []
        for path in set(per_file) | set(file_bonus):
            scores = sorted(per_file.get(path, []), reverse=True)
            total = (scores[0] if scores else 0) + FILE_SECOND_WEIGHT * (scores[1] if len(scores) > 1 else 0) \
                + file_bonus.get(path, 0)
            reasons = list(file_reasons.get(path, []))
            top_syms = [r for r in symbols if r.path == path][:2]
            for r in top_syms:
                reasons.append(f"contains `{r.qualname}` ({'; '.join(r.reasons[:2])})")
            files.append(RankedFile(path, round(total, 4), reasons=reasons))
        files.sort(key=lambda f: (-f.score, f.path))
        for i, f in enumerate(files, 1):
            f.rank = i

        tests = self._candidate_tests(index, files)
        context = self._context(index, files, symbols)
        return RetrievalResult(self.name, files, symbols[: self.max_symbols * 2], tests, context, terms,
                               time.perf_counter() - t0)

    # --------------------------------------------------------------- helpers
    def _candidate_tests(self, index: RepoIndex, files: List[RankedFile]) -> List[RankedFile]:
        out: Dict[str, RankedFile] = {}
        for f in files[: self.top_k_files]:
            for test in sorted(index.tests_for_source.get(f.path, ())):
                if test not in out:
                    out[test] = RankedFile(test, f.score, reasons=[f"tests `{f.path}` (import or naming link)"])
                else:
                    out[test].reasons.append(f"tests `{f.path}`")
        tests = sorted(out.values(), key=lambda t: (-t.score, t.path))
        for i, t in enumerate(tests, 1):
            t.rank = i
        return tests[:6]

    def _context(self, index: RepoIndex, files: List[RankedFile], symbols: List[RankedSymbol]) -> List[ContextSnippet]:
        snippets: List[ContextSnippet] = []
        used = 0
        top_files = {f.path for f in files[: self.top_k_files]}
        chosen = [s for s in symbols if s.path in top_files][: self.max_symbols]
        for s in chosen:
            lines = index.files[s.path].split("\n")
            body = "\n".join(lines[s.start_line - 1: s.end_line])
            text = number_lines(body, s.start_line)
            if used + len(text) > self.char_budget:
                break
            snippets.append(ContextSnippet(s.path, s.start_line, s.end_line, f"{s.kind} {s.qualname}", text))
            used += len(text)
        # module-level code (constants, imports) of the top files
        for f in files[: self.top_k_files]:
            chunk = next((c for c in index.chunks if c.path == f.path and c.kind == "module"), None)
            if chunk and chunk.text.strip():
                text = chunk.text.strip()[:1500]
                if used + len(text) > self.char_budget:
                    break
                snippets.append(ContextSnippet(f.path, 1, chunk.end_line, "module-level code (outside functions)", text))
                used += len(text)
        return snippets


def _repro_imports(source: str):
    """(module, name) pairs imported by the reproduction test. Parsed, never executed."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                out.append((node.module, alias.name))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                out.append((alias.name, ""))
    return out
