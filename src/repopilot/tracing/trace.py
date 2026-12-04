"""Structured run traces.

A trace is an ordered list of events. Each event has a monotonically increasing
sequence number, a UTC timestamp, a step name, a kind and a JSON payload. Steps
record their duration and outcome. All payloads are passed through secret
redaction before they are stored. Format: see docs/ARCHITECTURE.md#trace-format.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List

from ..utils.redact import redact_obj

TRACE_SCHEMA_VERSION = 1


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class TraceRecorder:
    def __init__(self, run_id: str):
        self.run_id = run_id
        self.events: List[Dict[str, Any]] = []
        self._t0 = time.perf_counter()
        self.step_timings: Dict[str, float] = {}

    def event(self, step: str, kind: str, **data) -> Dict[str, Any]:
        ev = {"seq": len(self.events) + 1, "ts": utcnow(), "t_ms": round((time.perf_counter() - self._t0) * 1000, 1),
              "step": step, "kind": kind, "data": redact_obj(data)}
        self.events.append(ev)
        return ev

    @contextmanager
    def step(self, name: str, **data):
        self.event(name, "step_started", **data)
        t = time.perf_counter()
        box: Dict[str, Any] = {"status": "ok", "summary": {}}
        try:
            yield box
        except Exception as exc:
            box["status"] = "error"
            self.event(name, "error", error_type=type(exc).__name__, message=str(exc)[:500])
            raise
        finally:
            dur = round(time.perf_counter() - t, 4)
            self.step_timings[name] = self.step_timings.get(name, 0.0) + dur
            self.event(name, "step_finished", status=box["status"], duration_s=dur, summary=box.get("summary", {}))

    def to_list(self) -> List[Dict[str, Any]]:
        return list(self.events)
