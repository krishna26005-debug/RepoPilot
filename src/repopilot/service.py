"""Wiring: builds pipelines, strategies and retrievers from settings. Used by the
API, the UI and the scripts so that all three behave identically."""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

from .agents.llm_agent import LLMPatchAgent
from .agents.providers.factory import get_provider
from .agents.search_repair import TemplateSearchRepair
from .config import RECORDED_RUNS_DIR, Settings, get_settings
from .evaluation.benchmark import get_case
from .evaluation.prepare import load_lock
from .retrieval.baseline import KeywordBaselineRetriever
from .retrieval.symbol_aware import SymbolAwareRetriever
from .sandbox.docker_runner import DockerSandbox
from .storage.db import RunStore
from .testing.runner import TestRunner
from .workflows.pipeline import Pipeline, spec_from_case

RETRIEVERS = {"repopilot_symbol_aware": SymbolAwareRetriever, "keyword_baseline": KeywordBaselineRetriever}
STRATEGIES = ("template_search", "llm_agent")


class ExecutionDisabled(PermissionError):
    pass


def make_retriever(name: str, settings: Settings):
    if name not in RETRIEVERS:
        raise ValueError(f"unknown retriever {name!r}")
    return RETRIEVERS[name](char_budget=settings.limits.context_char_budget)


def make_strategy(name: str, settings: Settings):
    if name == "template_search":
        return TemplateSearchRepair()
    if name == "llm_agent":
        provider = get_provider(settings)
        if provider is None:
            raise ValueError("llm_agent requires REPOPILOT_PROVIDER (anthropic or openai_compatible)")
        return LLMPatchAgent(provider, settings.limits.max_agent_tool_calls, settings.limits.tool_output_chars)
    raise ValueError(f"unknown strategy {name!r}")


def make_pipeline(settings: Optional[Settings] = None) -> Pipeline:
    settings = settings or get_settings()
    return Pipeline(TestRunner(DockerSandbox(settings.sandbox), settings.limits), settings)


def run_case(case_id: str, strategy: str = "template_search", retriever: str = "repopilot_symbol_aware",
             settings: Optional[Settings] = None, store: Optional[RunStore] = None) -> dict:
    settings = settings or get_settings()
    if settings.is_public:
        raise ExecutionDisabled("execution is disabled in public demo mode")
    case = get_case(case_id)
    base = load_lock(settings)["cases"][case_id]["base_commit"]
    art = make_pipeline(settings).run(spec_from_case(case, base), make_strategy(strategy, settings),
                                      make_retriever(retriever, settings))
    store = store or RunStore(settings.db_path)
    store.save(art.record)
    return art.record


def recorded_runs(directory: Path = RECORDED_RUNS_DIR) -> List[dict]:
    runs = []
    for p in sorted(directory.glob("*.json")):
        try:
            runs.append(json.loads(p.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue
    return runs


def provider_status(settings: Optional[Settings] = None) -> dict:
    settings = settings or get_settings()
    if settings.provider in ("", "none"):
        return {"configured": False, "provider": "none", "note": "No model provider configured; offline mode."}
    try:
        p = get_provider(settings)
        return {"configured": True, **p.describe()}
    except Exception as exc:  # noqa: BLE001
        return {"configured": False, "provider": settings.provider, "error": str(exc)[:200]}
