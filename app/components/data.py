"""Data access for the dashboard (recorded runs, local runs, benchmark results)."""

from __future__ import annotations

import json
from typing import Dict, List, Optional

import streamlit as st

from repopilot.config import REPORTS_DIR, get_settings
from repopilot.evaluation.benchmark import load_cases
from repopilot.service import recorded_runs

RESULTS = REPORTS_DIR / "results" / "latest.json"
SWEBENCH_RESULTS = REPORTS_DIR / "results" / "swebench_latest.json"


def settings():
    return get_settings()


@st.cache_data(show_spinner=False)
def cases() -> List[dict]:
    out = []
    for c in load_cases():
        i = c.issue
        out.append({"case_id": c.case_id, "split": c.split, "repository": c.repository, "title": i["title"],
                    "body": i["body"], "steps": i.get("reproduction_steps", []),
                    "expected": i.get("expected_behavior", ""), "repro_test": c.repro_test})
    return out


@st.cache_data(show_spinner=False)
def results() -> Optional[dict]:
    if not RESULTS.exists():
        return None
    return json.loads(RESULTS.read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def swebench_results() -> Optional[dict]:
    if not SWEBENCH_RESULTS.exists():
        return None
    return json.loads(SWEBENCH_RESULTS.read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def recorded() -> Dict[str, dict]:
    """key: '<case_id>__<config>'"""
    out = {}
    for r in recorded_runs():
        cfg = (r.get("recorded_from") or {}).get("config", "run")
        out[f"{r['case_id']}__{cfg}"] = r
    return out


def local_store():
    s = settings()
    if s.is_public:
        return None
    from repopilot.storage.db import RunStore
    return RunStore(s.db_path)


def local_runs_for(case_id: str) -> List[dict]:
    store = local_store()
    if store is None:
        return []
    return [r for r in store.list(200) if r["case_id"] == case_id]


def sandbox_status() -> dict:
    s = settings()
    if s.is_public:
        return {"available": False, "reason": "public demo: execution disabled"}
    if "sandbox_status" not in st.session_state:
        from repopilot.sandbox.docker_runner import DockerSandbox
        st.session_state["sandbox_status"] = DockerSandbox(s.sandbox).status()
    return st.session_state["sandbox_status"]
