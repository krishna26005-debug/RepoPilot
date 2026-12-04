"""AST-located mutation operators for template-based search repair.

Operators (frozen before evaluating the held-out split):
  cmp   comparison swaps   < <= > >= == != is/is not in/not in
  bool  and <-> or
  arith + <-> -, * <-> /, / <-> //
  const integer constant +1 / -1
  not   remove a unary `not`
Edits are made by replacing the exact source span located through AST
positions, so formatting elsewhere is untouched.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

from ..patches.unidiff import make_unified_diff

CMP_SWAPS = {"<": ["<=", ">"], "<=": ["<", ">="], ">": [">=", "<"], ">=": [">", "<="], "==": ["!="],
             "!=": ["=="], "is": ["is not"], "is not": ["is"], "in": ["not in"], "not in": ["in"]}
BOOL_SWAPS = {"and": "or", "or": "and"}
ARITH_SWAPS = {"+": ["-"], "-": ["+"], "*": ["/"], "/": ["//", "*"], "//": ["/"]}
OPERATOR_FAMILIES = ("cmp", "bool", "arith", "const", "not")


@dataclass
class Mutant:
    path: str
    symbol: str
    line: int
    operator: str
    before: str
    after: str
    new_source: str


class _Offsets:
    def __init__(self, source: str):
        self.lines = source.split("\n")
        self.starts = [0]
        for line in self.lines[:-1]:
            self.starts.append(self.starts[-1] + len(line) + 1)

    def abs(self, lineno: int, col_bytes: int) -> int:
        line = self.lines[lineno - 1]
        col = len(line.encode("utf-8")[:col_bytes].decode("utf-8", errors="ignore"))
        return self.starts[lineno - 1] + col


def _span(off: _Offsets, node) -> Tuple[int, int]:
    return off.abs(node.lineno, node.col_offset), off.abs(node.end_lineno, node.end_col_offset)


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip(" ()\t\n\\"))


def _gap_edits(source: str, start: int, end: int, current: str, replacement: str) -> Optional[Tuple[int, int]]:
    gap = source[start:end]
    if _norm_ws(gap) != current:
        return None
    m = re.search(r"\b" + r"\s+".join(map(re.escape, current.split())) + r"\b" if current[0].isalpha()
                  else re.escape(current) + r"(?![=<>/])", gap)
    if not m:
        return None
    return start + m.start(), start + m.end()


def mutants_for_function(path: str, source: str, func: ast.AST, qualname: str) -> List[Mutant]:
    off = _Offsets(source)
    out: List[Mutant] = []
    seen = set()

    def emit(a: int, b: int, text: str, operator: str, lineno: int):
        new = source[:a] + text + source[b:]
        if new == source or new in seen:
            return
        try:
            ast.parse(new)
        except SyntaxError:
            return
        seen.add(new)
        line_before = off.lines[lineno - 1].strip()
        line_after = new.split("\n")[lineno - 1].strip()
        out.append(Mutant(path, qualname, lineno, operator, line_before, line_after, new))

    for node in ast.walk(func):
        if isinstance(node, ast.Compare):
            operands = [node.left, *node.comparators]
            for i, op in enumerate(node.ops):
                cur = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!=",
                       ast.Is: "is", ast.IsNot: "is not", ast.In: "in", ast.NotIn: "not in"}[type(op)]
                g0 = _span(off, operands[i])[1]
                g1 = _span(off, operands[i + 1])[0]
                for rep in CMP_SWAPS[cur]:
                    loc = _gap_edits(source, g0, g1, cur, rep)
                    if loc:
                        emit(loc[0], loc[1], rep, f"cmp:{cur}->{rep}", node.lineno)
        elif isinstance(node, ast.BoolOp):
            cur = "and" if isinstance(node.op, ast.And) else "or"
            for i in range(1, len(node.values)):
                g0 = _span(off, node.values[i - 1])[1]
                g1 = _span(off, node.values[i])[0]
                loc = _gap_edits(source, g0, g1, cur, BOOL_SWAPS[cur])
                if loc:
                    emit(loc[0], loc[1], BOOL_SWAPS[cur], f"bool:{cur}->{BOOL_SWAPS[cur]}", node.lineno)
        elif isinstance(node, ast.BinOp):
            cur = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "//"}.get(type(node.op))
            if cur:
                g0 = _span(off, node.left)[1]
                g1 = _span(off, node.right)[0]
                for rep in ARITH_SWAPS[cur]:
                    loc = _gap_edits(source, g0, g1, cur, rep)
                    if loc:
                        emit(loc[0], loc[1], rep, f"arith:{cur}->{rep}", node.lineno)
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            a, b = _span(off, node)
            for delta in (1, -1):
                emit(a, b, str(node.value + delta), f"const:{node.value}->{node.value + delta}", node.lineno)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            a, b = _span(off, node)
            inner = source[slice(*_span(off, node.operand))]
            emit(a, b, inner, "not:remove", node.lineno)
    out.sort(key=lambda m: m.line)
    return out


def find_function(tree: ast.AST, start_line: int) -> Optional[ast.AST]:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno == start_line:
            return node
    return None


def generate_candidates(targets: Iterable[Tuple[str, str, int]], files: dict, limit: int) -> List[dict]:
    """targets: ordered (path, qualname, start_line) of functions to mutate."""
    candidates: List[dict] = []
    trees = {}
    for path, qualname, start in targets:
        src = files.get(path)
        if src is None:
            continue
        if path not in trees:
            try:
                trees[path] = ast.parse(src)
            except SyntaxError:
                trees[path] = None
        tree = trees[path]
        func = find_function(tree, start) if tree else None
        if func is None:
            continue
        for m in mutants_for_function(path, src, func, qualname):
            candidates.append({
                "id": f"m{len(candidates) + 1:03d}", "path": path, "symbol": qualname, "line": m.line,
                "operator": m.operator, "before": m.before, "after": m.after,
                "diff": make_unified_diff(path, src, m.new_source),
            })
            if len(candidates) >= limit:
                return candidates
    return candidates
