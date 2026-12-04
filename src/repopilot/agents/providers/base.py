"""Provider-independent model interface."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Protocol


class ProviderError(RuntimeError):
    """Raised for any model-provider failure (network, auth, refusal, bad response)."""


@dataclass
class ModelResponse:
    text: str
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    stop_reason: str = ""
    latency_s: float = 0.0
    model: str = ""
    raw_meta: Dict = field(default_factory=dict)


class ModelProvider(Protocol):
    name: str
    model: str
    sends_data_externally: bool

    def complete(self, system: str, messages: List[Dict[str, str]], max_tokens: int = 8000) -> ModelResponse: ...

    def describe(self) -> dict: ...
