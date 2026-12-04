"""Versioned API schemas (v1)."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

API_VERSION = "v1"


class HealthOut(BaseModel):
    status: Literal["ok"]
    api_version: str
    app_version: str
    mode: Literal["local", "public"]
    execution_enabled: bool
    sandbox: Dict[str, Any]
    model_provider: Dict[str, Any]


class SampleRepositoryOut(BaseModel):
    name: str
    prepared: bool
    cases: List[str]


class IssueOut(BaseModel):
    case_id: str
    repository: str
    split: str
    title: str
    body: str
    reproduction_steps: List[str]
    expected_behavior: str
    has_reproduction_test: bool
    reproduction_test: Optional[str] = None


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(pattern=r"^[A-Z]{2}-\d{3}$")
    strategy: Literal["template_search", "llm_agent"] = "template_search"
    retriever: Literal["repopilot_symbol_aware", "keyword_baseline"] = "repopilot_symbol_aware"


class RunSummaryOut(BaseModel):
    run_id: str
    case_id: Optional[str]
    status: str
    outcome: Optional[str]
    strategy: str
    retriever: str
    execution_mode: str
    recorded: bool
    created_at: str


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["accept", "reject", "request_changes"]
    reviewer: str = Field(min_length=1, max_length=80)
    comment: str = Field(default="", max_length=2000)


class ErrorOut(BaseModel):
    detail: str
