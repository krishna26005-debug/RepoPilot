"""Searchable repository index.

Builds, from a workspace checkout:
  * per-file metadata (module name, test flag, parse errors, line counts)
  * AST symbols with line ranges, signatures and docstrings
  * resolved imports and test-file <-> source-file relationships
  * an in-memory SQLite FTS5 table of code chunks (one per symbol, plus a
    module-level chunk per file) for BM25 ranking

The call/reference information is name-based and approximate: dynamic dispatch,
monkey-patching and aliasing are not resolved.
"""

from __future__ import annotations

import re
import sqlite3
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

from .python_ast import ModuleInfo, Symbol, analyze_python, is_test_path, module_name_for

TEXT_SUFFIXES = {".py", ".md", ".rst", ".txt", ".toml", ".cfg", ".ini", ".yaml", ".yml", ".json"}
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def split_identifiers(text: str) -> str:
    """Expand identifiers so 'bulk_discount_rate' and 'isOverdue' also match their parts."""
    out = []
    for tok in _IDENT.findall(text):
        out.append(tok)
        parts = [p for p in re.split(r"_+", _CAMEL.sub("_", tok)) if p]
        if len(parts) > 1:
            out.extend(parts)
    return " ".join(out).lower()


@dataclass
class Chunk:
    id: int
    path: str
    symbol_id: Optional[str]
    name: str
    kind: str
    start_line: int
    end_line: int
    text: str


@dataclass
class RepoIndex:
    root: Path
    files: Dict[str, str] = field(default_factory=dict)  # path -> text (included text files only)
    modules: Dict[str, ModuleInfo] = field(default_factory=dict)  # path -> info (python only)
    module_to_path: Dict[str, str] = field(default_factory=dict)
    symbols: List[Symbol] = field(default_factory=list)
    chunks: List[Chunk] = field(default_factory=list)
    tests_for_source: Dict[str, Set[str]] = field(default_factory=lambda: defaultdict(set))
    sources_for_test: Dict[str, Set[str]] = field(default_factory=lambda: defaultdict(set))
    callers: Dict[str, Set[str]] = field(default_factory=lambda: defaultdict(set))  # name -> symbol ids calling it
    build_seconds: float = 0.0
    skipped: List[dict] = field(default_factory=list)
    _db: Optional[sqlite3.Connection] = None

    # ------------------------------------------------------------------ build
    @classmethod
    def build(cls, root: Path, paths: Iterable[str]) -> "RepoIndex":
        t0 = time.perf_counter()
        idx = cls(Path(root))
        for rel in sorted(paths):
            suffix = Path(rel).suffix.lower()
            if suffix not in TEXT_SUFFIXES:
                idx.skipped.append({"path": rel, "reason": "not an indexed text type"})
                continue
            try:
                raw = (idx.root / rel).read_bytes()
            except OSError as exc:
                idx.skipped.append({"path": rel, "reason": f"unreadable: {exc.__class__.__name__}"})
                continue
            if b"\x00" in raw[:4096]:
                idx.skipped.append({"path": rel, "reason": "binary content"})
                continue
            text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
            idx.files[rel] = text
            if suffix == ".py":
                info = analyze_python(rel, text)
                idx.modules[rel] = info
                idx.module_to_path[info.module] = rel
                idx.symbols.extend(info.symbols)
        idx._link_tests()
        idx._link_callers()
        idx._build_fts()
        idx.build_seconds = time.perf_counter() - t0
        return idx

    def resolve_module(self, module: str) -> Optional[str]:
        """Map a dotted module (or module.attr) to a repository path, if it is local."""
        parts = module.split(".")
        while parts:
            path = self.module_to_path.get(".".join(parts))
            if path:
                return path
            parts = parts[:-1]
        return None

    def imported_paths(self, info: ModuleInfo) -> Set[str]:
        out = set()
        for imp in info.imports:
            candidates = [f"{imp.module}.{n}" for n in imp.names] + [imp.module]
            for cand in candidates:
                p = self.resolve_module(cand) if cand else None
                if p and p != info.path:
                    out.add(p)
                    break
        return out

    def _link_tests(self) -> None:
        sources = {p for p, m in self.modules.items() if not m.is_test}
        by_stem = defaultdict(list)
        for p in sources:
            by_stem[Path(p).stem].append(p)
        for path, info in self.modules.items():
            if not info.is_test:
                continue
            linked = {p for p in self.imported_paths(info) if p in sources}
            stem = Path(path).stem
            for key in (stem[5:] if stem.startswith("test_") else None, stem[:-5] if stem.endswith("_test") else None):
                if key:
                    linked.update(by_stem.get(key, []))
            for src in linked:
                self.sources_for_test[path].add(src)
                self.tests_for_source[src].add(path)

    def _link_callers(self) -> None:
        for sym in self.symbols:
            for name in sym.calls:
                self.callers[name].add(sym.id)

    def _build_fts(self) -> None:
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.execute("CREATE VIRTUAL TABLE chunks USING fts5(cid UNINDEXED, path, name, signature, doc, body, "
                   "tokenize='porter unicode61')")
        cid = 0
        for path, text in self.files.items():
            lines = text.split("\n")
            info = self.modules.get(path)
            covered: Set[int] = set()
            if info:
                for sym in info.symbols:
                    body = "\n".join(lines[sym.start_line - 1: sym.end_line])
                    self.chunks.append(Chunk(cid, path, sym.id, sym.qualname, sym.kind, sym.start_line,
                                             sym.end_line, body))
                    db.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?)",
                               (cid, split_identifiers(path), split_identifiers(sym.qualname),
                                split_identifiers(sym.signature), sym.docstring.lower(), split_identifiers(body)))
                    covered.update(range(sym.start_line, sym.end_line + 1))
                    cid += 1
                # import statements are structure (captured in `imports`), not content
                covered.update(i for i, l in enumerate(lines, 1) if l.lstrip().startswith(("import ", "from ")))
            rest = "\n".join(l for i, l in enumerate(lines, 1) if i not in covered)
            doc = info.docstring if info else ""
            self.chunks.append(Chunk(cid, path, None, module_name_for(path) if path.endswith(".py") else path,
                                     "module", 1, len(lines), rest[:20_000]))
            db.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?)",
                       (cid, split_identifiers(path), split_identifiers(module_name_for(path)), "",
                        doc.lower(), split_identifiers(rest[:20_000])))
            cid += 1
        db.commit()
        self._db = db

    # ----------------------------------------------------------------- query
    def fts_search(self, terms: List[str], limit: int = 50) -> List[tuple]:
        """BM25 search over chunks. Returns (chunk, score) with higher = better."""
        if not self._db or not terms:
            return []
        safe = sorted({t for t in terms if re.fullmatch(r"[a-z0-9]{2,40}", t)})
        if not safe:
            return []
        query = " OR ".join(f'"{t}"' for t in safe)
        # column weights: cid(unused), path, name, signature, doc, body; porter stemming
        rows = self._db.execute(
            "SELECT cid, bm25(chunks, 0.0, 2.0, 5.0, 3.0, 1.5, 1.0) AS s FROM chunks WHERE chunks MATCH ? "
            "ORDER BY s LIMIT ?", (query, limit)).fetchall()
        return [(self.chunks[int(cid)], -float(s)) for cid, s in rows]

    def symbols_named(self, name: str) -> List[Symbol]:
        return [s for s in self.symbols if s.name == name]

    def symbol_by_id(self, sid: str) -> Optional[Symbol]:
        for s in self.symbols:
            if s.id == sid:
                return s
        return None

    def source_paths(self) -> List[str]:
        return [p for p, m in self.modules.items() if not m.is_test]

    def test_paths(self) -> List[str]:
        return [p for p in self.files if p.endswith(".py") and is_test_path(p)]

    def stats(self) -> dict:
        return {
            "files_indexed": len(self.files),
            "python_modules": len(self.modules),
            "test_modules": sum(1 for m in self.modules.values() if m.is_test),
            "symbols": len(self.symbols),
            "classes": sum(1 for s in self.symbols if s.kind == "class"),
            "functions": sum(1 for s in self.symbols if s.kind in ("function", "async_function")),
            "methods": sum(1 for s in self.symbols if s.kind == "method"),
            "chunks": len(self.chunks),
            "parse_errors": [{"path": p, "error": m.parse_error} for p, m in self.modules.items() if m.parse_error],
            "test_links": sum(len(v) for v in self.tests_for_source.values()),
            "skipped": len(self.skipped),
            "build_seconds": round(self.build_seconds, 4),
        }
