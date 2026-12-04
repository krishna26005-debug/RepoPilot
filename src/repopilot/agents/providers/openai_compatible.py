"""Generic OpenAI-compatible chat-completions provider, intended for LOCAL models
(e.g. Ollama at http://localhost:11434/v1). Uses httpx; the API key, if any, is
read from REPOPILOT_OPENAI_COMPAT_API_KEY at call time and never logged.
"""

from __future__ import annotations

import os
import time
from typing import Dict, List

import httpx

from .base import ModelResponse, ProviderError


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, model: str, base_url: str = "", timeout_s: float = 300.0, transport=None):
        if not model:
            raise ProviderError("REPOPILOT_MODEL must name the local model (e.g. qwen2.5-coder:7b)")
        self.model = model
        self.base_url = (base_url or os.environ.get("REPOPILOT_OPENAI_COMPAT_BASE_URL", "http://localhost:11434/v1")).rstrip("/")
        self.timeout_s = timeout_s
        self._transport = transport
        host = httpx.URL(self.base_url).host or ""
        self.sends_data_externally = host not in ("localhost", "127.0.0.1", "::1")

    def describe(self) -> dict:
        return {"provider": self.name, "model": self.model, "base_url_host": httpx.URL(self.base_url).host,
                "timeout_s": self.timeout_s, "sends_data_externally": self.sends_data_externally}

    def complete(self, system: str, messages: List[Dict[str, str]], max_tokens: int = 8000) -> ModelResponse:
        headers = {}
        key = os.environ.get("REPOPILOT_OPENAI_COMPAT_API_KEY")
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body = {"model": self.model, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, *messages]}
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout_s, transport=self._transport) as client:
                r = client.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
                r.raise_for_status()
                data = r.json()
            choice = data["choices"][0]
            text = choice["message"]["content"] or ""
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise ProviderError(f"{type(exc).__name__}: {str(exc)[:300]}") from exc
        usage = data.get("usage") or {}
        return ModelResponse(text, usage.get("prompt_tokens"), usage.get("completion_tokens"),
                             choice.get("finish_reason") or "", time.perf_counter() - t0, data.get("model", self.model))
