"""Template-based search repair: a deterministic, NON-LLM patch strategy.

1. Requires a reproduction test that fails before patching (the oracle).
2. Generates mutation candidates (see mutations.py) inside functions of the
   top-ranked files from retrieval, in retrieval order.
3. Evaluates candidates in ONE sandbox container: reproduction test first, then
   the regression suite; the first candidate passing both is proposed.

This can only repair bugs that are a single operator/constant away from the
intended code. It does not read or "understand" the issue text beyond the
retrieval ranking. It is a baseline repair engine, not an AI agent.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from .base import PatchContext, PatchProposal
from .mutations import OPERATOR_FAMILIES, generate_candidates


class TemplateSearchRepair:
    name = "template_search"
    label = "Template-based search repair (deterministic, no LLM)"
    uses_model = False

    def __init__(self, top_k_files: int = 3, max_candidates: Optional[int] = None):
        self.top_k_files = top_k_files
        self.max_candidates = max_candidates

    def describe(self) -> dict:
        return {"name": self.name, "label": self.label, "uses_model": False, "operators": list(OPERATOR_FAMILIES),
                "top_k_files": self.top_k_files}

    def _targets(self, ctx: PatchContext) -> List[Tuple[str, str, int]]:
        top_files = ctx.retrieval.top_paths(self.top_k_files)
        ordered: List[Tuple[str, str, int]] = []
        seen = set()
        for rs in ctx.retrieval.symbols:  # symbol-aware ranking, if the retriever provides one
            if rs.path in top_files and rs.kind in ("function", "async_function", "method") and rs.id not in seen:
                ordered.append((rs.path, rs.qualname, rs.start_line))
                seen.add(rs.id)
        for path in top_files:  # then every remaining function, file by file
            info = ctx.index.modules.get(path)
            for sym in (info.symbols if info else []):
                if sym.kind in ("function", "async_function", "method") and sym.id not in seen:
                    ordered.append((sym.path, sym.qualname, sym.start_line))
                    seen.add(sym.id)
        return ordered

    def propose(self, ctx: PatchContext) -> PatchProposal:
        if not ctx.issue.reproduction_test:
            return PatchProposal("needs_clarification", question=(
                "This strategy needs a failing reproduction test to validate a fix. Please provide a minimal "
                "failing example: the exact input, the observed output and the expected output."),
                metadata={"reason": "no reproduction test supplied"})
        limit = self.max_candidates or ctx.limits.max_search_candidates
        targets = self._targets(ctx)
        candidates = generate_candidates(targets, ctx.index.files, limit)
        ctx.trace.event("patching", "tool_call", tool="generate_mutation_candidates",
                        args={"files": ctx.retrieval.top_paths(self.top_k_files), "functions": len(targets),
                              "limit": limit},
                        result={"candidates": len(candidates)})
        if not candidates:
            return PatchProposal("no_patch", rationale="No mutation sites in the retrieved functions.",
                                 metadata={"candidates_generated": 0, "functions_considered": len(targets)})
        outcome = ctx.runner.search(ctx.workspace, ctx.files, [{"id": c["id"], "diff": c["diff"]} for c in candidates],
                                    ctx.commands, ctx.extra_files)
        evaluated = [c for c in outcome.candidates if "skipped" not in c]
        ctx.trace.event("patching", "tool_call", tool="sandbox_candidate_search",
                        args={"candidates": len(candidates), "commands": [c.display() for c in ctx.commands]},
                        result={"ok": outcome.ok, "evaluated": len(evaluated), "first_passing": outcome.first_passing,
                                "duration_s": round(outcome.duration_s, 2), "error": outcome.error})
        meta = {"candidates_generated": len(candidates), "candidates_evaluated": len(evaluated),
                "functions_considered": len(targets), "search_seconds": round(outcome.duration_s, 2),
                "attempts": [{"id": c["id"], "applied": c.get("applied"), "passed": c.get("passed"),
                              "failed_at": next((r["id"] for r in c.get("commands", []) if r["exit_code"] != 0), None)}
                             for c in evaluated][:100]}
        if not outcome.ok:
            return PatchProposal("error", rationale=f"Sandbox search failed: {outcome.error}", metadata=meta)
        if not outcome.first_passing:
            return PatchProposal("no_patch", rationale=(
                f"None of the {len(evaluated)} evaluated single-edit candidates made the reproduction test and "
                f"the regression suite pass."), metadata=meta)
        chosen = next(c for c in candidates if c["id"] == outcome.first_passing)
        meta["chosen"] = {k: chosen[k] for k in ("id", "path", "symbol", "line", "operator", "before", "after")}
        return PatchProposal("proposed", chosen["diff"], rationale=(
            f"Candidate {chosen['id']} ({chosen['operator']}) in `{chosen['symbol']}` line {chosen['line']} made the "
            f"reproduction test and the existing test suite pass in the sandbox: `{chosen['before']}` → "
            f"`{chosen['after']}`. Passing these tests does not prove the change is the intended fix."),
            metadata=meta)

    def revise(self, ctx, previous, feedback):
        return None
