"""Scripted provider for automated tests only. Returns pre-written responses in
order; it is never offered in the UI and never reported as a model."""

from __future__ import annotations

from typing import Dict, List

from .base import ModelResponse, ProviderError


class ScriptedProvider:
    name = "scripted_test_double"
    sends_data_externally = False

    def __init__(self, responses: List[str], model: str = "scripted"):
        self.responses = list(responses)
        self.model = model
        self.calls: List[List[Dict[str, str]]] = []

    def describe(self) -> dict:
        return {"provider": self.name, "model": self.model, "note": "test double, not a model"}

    def complete(self, system, messages, max_tokens=8000) -> ModelResponse:
        self.calls.append(list(messages))
        if not self.responses:
            raise ProviderError("scripted provider exhausted")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return ModelResponse(item, 100, 50, "end_turn", 0.0, self.model)
