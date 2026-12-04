"""SQLite persistence for runs and review decisions (SQLAlchemy 2.0)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from sqlalchemy import ForeignKey, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

from ..workflows.state import REVIEW_DECISIONS, RunStatus, check_transition


class Base(DeclarativeBase):
    pass


class RunRow(Base):
    __tablename__ = "runs"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[Optional[str]] = mapped_column(String(32))
    strategy: Mapped[str] = mapped_column(String(64))
    retriever: Mapped[str] = mapped_column(String(64))
    execution_mode: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[str] = mapped_column(String(40))
    record_json: Mapped[str] = mapped_column(Text)
    reviews: Mapped[List["ReviewRow"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class ReviewRow(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), index=True)
    decision: Mapped[str] = mapped_column(String(32))
    reviewer: Mapped[str] = mapped_column(String(80))
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(40))
    run: Mapped[RunRow] = relationship(back_populates="reviews")


class ReviewNotAllowed(ValueError):
    pass


class RunStore:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(f"sqlite:///{db_path.as_posix()}", future=True)
        Base.metadata.create_all(self.engine)

    def save(self, record: dict) -> None:
        with Session(self.engine) as s:
            row = s.get(RunRow, record["run_id"]) or RunRow(run_id=record["run_id"])
            row.case_id = record.get("case_id")
            row.status = record["status"]
            row.outcome = record.get("outcome")
            row.strategy = record["strategy"]["name"]
            row.retriever = record["retriever"]
            row.execution_mode = record["execution_mode"]
            row.created_at = record["created_at"]
            row.record_json = json.dumps(record)
            s.merge(row)
            s.commit()

    def get(self, run_id: str) -> Optional[dict]:
        with Session(self.engine) as s:
            row = s.get(RunRow, run_id)
            return json.loads(row.record_json) if row else None

    def list(self, limit: int = 100) -> List[dict]:
        with Session(self.engine) as s:
            rows = s.scalars(select(RunRow).order_by(RunRow.created_at.desc()).limit(limit)).all()
            return [{"run_id": r.run_id, "case_id": r.case_id, "status": r.status, "outcome": r.outcome,
                     "strategy": r.strategy, "retriever": r.retriever, "execution_mode": r.execution_mode,
                     "created_at": r.created_at} for r in rows]

    def add_review(self, run_id: str, decision: str, reviewer: str, comment: str = "") -> dict:
        if decision not in REVIEW_DECISIONS:
            raise ReviewNotAllowed(f"decision must be one of {sorted(REVIEW_DECISIONS)}")
        record = self.get(run_id)
        if record is None:
            raise KeyError(run_id)
        try:
            new_status = check_transition(RunStatus(record["status"]), REVIEW_DECISIONS[decision])
        except Exception as exc:
            raise ReviewNotAllowed(f"run in status {record['status']!r} cannot be reviewed") from exc
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        entry = {"decision": decision, "reviewer": reviewer[:80], "comment": comment[:2000], "at": now,
                 "effect": "recorded locally only; nothing was merged, pushed or deployed"}
        record["status"] = new_status.value
        record["status_history"].append({"status": new_status.value, "at": now, "detail": f"human review: {decision}"})
        record["review"]["status"] = new_status.value
        record["review"]["history"].append(entry)
        record["trace"].append({"seq": len(record["trace"]) + 1, "ts": now, "t_ms": None, "step": "review",
                                "kind": "human_review", "data": entry})
        with Session(self.engine) as s:
            s.add(ReviewRow(run_id=run_id, decision=decision, reviewer=reviewer[:80], comment=comment[:2000],
                            created_at=now))
            s.commit()
        self.save(record)
        return record
