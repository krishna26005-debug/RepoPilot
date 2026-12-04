"""Evaluator-only reference-fix "strategy" used to sanity-check the benchmark.

It replays the inverse of each case's bug injection. It exists to prove that
every case is solvable inside the pipeline (patch validates, applies, passes the
reproduction, regression and hidden tests). It is never offered as a repair
strategy and its results are never reported as system performance.
"""

from __future__ import annotations

from .prepare import reference_patch
from ..agents.base import PatchProposal


class ReferenceOracle:
    name = "reference_oracle"
    label = "Reference fix replay (evaluator oracle, sanity check only)"
    uses_model = False

    def __init__(self, case):
        self.case = case

    def describe(self) -> dict:
        return {"name": self.name, "label": self.label, "uses_model": False, "evaluator_only": True}

    def propose(self, ctx) -> PatchProposal:
        if self.case.load_eval()["expected_outcome"] == "needs_clarification":
            return PatchProposal("needs_clarification", question="(oracle) case is ambiguous by design")
        return PatchProposal("proposed", reference_patch(self.case), "reference fix (inverse of bug injection)")

    def revise(self, ctx, previous, feedback):
        return None
