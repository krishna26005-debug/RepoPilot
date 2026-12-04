"""Python source analysis with the standard-library `ast` module.

Parsing never executes repository code. Files that fail to parse are recorded
with their error and still indexed as plain text so lexical search covers them.
"""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field
from typing import List, Optional


@dataclass
class Symbol:
    name: str
    qualname: str
    kind: str  # function | async_function | method | class
    path: str
    start_line: int
    end_line: int
    signature: str = ""
    docstring: str = ""
    parent: Optional[str] = None
    calls: List[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"{self.path}::{self.qualname}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id
        return d


@dataclass
class ImportRef:
    module: str  # absolute (resolved) module when possible
    names: List[str]
    level: int = 0
    line: int = 0


@dataclass
class ModuleInfo:
    path: str
    module: str
    is_test: bool
    line_count: int
    docstring: str = ""
    symbols: List[Symbol] = field(default_factory=list)
    imports: List[ImportRef] = field(default_factory=list)
    parse_error: Optional[str] = None


def module_name_for(path: str) -> str:
    """'pkg/sub/mod.py' -> 'pkg.sub.mod'; 'pkg/__init__.py' -> 'pkg'."""
    parts = path[:-3].split("/") if path.endswith(".py") else path.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    if parts and parts[0] == "src" and len(parts) > 1:
        parts = parts[1:]
    return ".".join(parts)


def is_test_path(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    parts = path.split("/")
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py" or \
        any(p in ("tests", "test") for p in parts[:-1])


def _signature(node) -> str:
    try:
        args = ast.unparse(node.args)
    except Exception:  # pragma: no cover - defensive
        args = "..."
    ret = ""
    if getattr(node, "returns", None) is not None:
        try:
            ret = " -> " + ast.unparse(node.returns)
        except Exception:  # pragma: no cover
            ret = ""
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {node.name}({args}){ret}"


def _calls(node) -> List[str]:
    names = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            f = sub.func
            if isinstance(f, ast.Name):
                names.append(f.id)
            elif isinstance(f, ast.Attribute):
                names.append(f.attr)
    return sorted(set(names))


def _resolve_import(current_module: str, is_package: bool, module: Optional[str], level: int) -> str:
    if level == 0:
        return module or ""
    base = current_module.split(".")
    if not is_package:
        base = base[:-1]
    if level > 1:
        base = base[: len(base) - (level - 1)] if level - 1 <= len(base) else []
    return ".".join([*base, module] if module else base)


def analyze_python(path: str, source: str) -> ModuleInfo:
    module = module_name_for(path)
    info = ModuleInfo(path=path, module=module, is_test=is_test_path(path),
                      line_count=source.count("\n") + (0 if source.endswith("\n") or not source else 1))
    if not source.strip():
        return info
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError) as exc:
        lineno = getattr(exc, "lineno", None)
        info.parse_error = f"{type(exc).__name__}: {getattr(exc, 'msg', str(exc))}" + (f" (line {lineno})" if lineno else "")
        return info
    info.docstring = (ast.get_docstring(tree) or "")[:500]
    is_package = path.endswith("__init__.py")

    def visit(body, parent_qual: Optional[str], parent_is_class: bool):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = f"{parent_qual}.{node.name}" if parent_qual else node.name
                kind = "method" if parent_is_class else ("async_function" if isinstance(node, ast.AsyncFunctionDef) else "function")
                info.symbols.append(Symbol(
                    node.name, qual, kind, path, node.lineno, getattr(node, "end_lineno", None) or node.lineno,
                    _signature(node), (ast.get_docstring(node) or "")[:400], parent_qual, _calls(node)))
                visit(node.body, qual, False)
            elif isinstance(node, ast.ClassDef):
                qual = f"{parent_qual}.{node.name}" if parent_qual else node.name
                bases = ", ".join(ast.unparse(b) for b in node.bases)
                info.symbols.append(Symbol(
                    node.name, qual, "class", path, node.lineno, getattr(node, "end_lineno", None) or node.lineno,
                    f"class {node.name}({bases})" if bases else f"class {node.name}",
                    (ast.get_docstring(node) or "")[:400], parent_qual, []))
                visit(node.body, qual, True)

    visit(tree.body, None, False)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                info.imports.append(ImportRef(alias.name, [], 0, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            resolved = _resolve_import(module, is_package, node.module, node.level)
            info.imports.append(ImportRef(resolved, [a.name for a in node.names], node.level, node.lineno))
    return info
