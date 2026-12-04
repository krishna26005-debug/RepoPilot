"""Anthropic Messages API provider (official `anthropic` SDK, optional dependency).

Credentials are resolved by the SDK from the environment (ANTHROPIC_API_KEY or
an `ant auth login` profile); RepoPilot never reads or stores them.
Repository excerpts and issue text ARE sent to Anthropic when this provider is used.
Server-side refusal fallbacks are enabled by default (REPOPILOT_ANTHROPIC_FALLBACKS=0 disables).
"""

from __future__ import annotations

import os
import time
from typing import Dict, List

from .base import ModelResponse, ProviderError

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"
    sends_data_externally = True

    def __init__(self, model: str = "", effort: str = "high", timeout_s: float = 300.0, client=None):
        self.model = model or DEFAULT_MODEL
        self.effort = effort
        self.timeout_s = timeout_s
        self.use_fallbacks = os.environ.get("REPOPILOT_ANTHROPIC_FALLBACKS", "1") != "0"
        self._client = client

    def _get_client(self):
        if self._client is None:
            try:
                import anthropic  # noqa: PLC0415  (optional dependency)
            except ImportError as exc:
                raise ProviderError("the `anthropic` package is not installed (pip install -r requirements-llm.txt)") from exc
            self._client = anthropic.Anthropic(timeout=self.timeout_s, max_retries=2)
        return self._client

    def describe(self) -> dict:
        return {"provider": self.name, "model": self.model, "effort": self.effort, "timeout_s": self.timeout_s,
                "server_side_fallbacks": self.use_fallbacks, "sends_data_externally": True}

    def complete(self, system: str, messages: List[Dict[str, str]], max_tokens: int = 8000) -> ModelResponse:
        client = self._get_client()
        kwargs = dict(model=self.model, max_tokens=max_tokens, system=system, messages=messages,
                      output_config={"effort": self.effort})
        t0 = time.perf_counter()
        try:
            if self.use_fallbacks:
                resp = client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                resp = client.messages.create(**kwargs)
        except Exception as exc:  # SDK raises typed errors; all are provider failures here
            raise ProviderError(f"{type(exc).__name__}: {str(exc)[:300]}") from exc
        latency = time.perf_counter() - t0
        stop = getattr(resp, "stop_reason", "") or ""
        if stop == "refusal":
            raise ProviderError("model declined the request (stop_reason=refusal)")
        text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
        usage = getattr(resp, "usage", None)
        return ModelResponse(text, getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None), stop,
                             latency, getattr(resp, "model", self.model))
