"""Pydantic v2 schemas for FSRS state, performance signals, memory stage, and review logs."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class TaskMeasureType(StrEnum):
    """Constructed-response measurement modality."""

    FR = "FR"  # Free Constructed-Response (Block 2: spontaneous Speaking/Writing)
    CR = "CR"  # Constrained Constructed-Response (Block 1: guided Active Recall)


class MemoryStage(StrEnum):
    """Cognitive memory stage for a learning unit."""

    DECLARATIVE = "declarative"
    PROCEDURAL = "procedural"


class FSRSCardState(BaseModel):
    """Full FSRS scheduling state persisted per ErrorNode or ActiveChunk."""

    model_config = ConfigDict(extra="forbid")

    due_at: datetime
    stability: float = Field(default=0.0, ge=0.0)
    difficulty: float = Field(default=5.0, ge=1.0, le=10.0)
    elapsed_days: float = Field(default=0.0, ge=0.0)
    scheduled_days: float = Field(default=0.0, ge=0.0)
    reps: int = Field(default=0, ge=0)
    lapses: int = Field(default=0, ge=0)
    fsrs_state: int = Field(default=0, ge=0, le=3)
    step: int | None = Field(default=0, ge=0)
    last_review_at: datetime | None = None
    target_reached: bool = False

    @field_validator("due_at")
    @classmethod
    def _normalize_due_at(cls, value: datetime) -> datetime:
        normalized = _ensure_utc(value)
        assert normalized is not None
        return normalized

    @field_validator("last_review_at")
    @classmethod
    def _normalize_last_review(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc(value)


class PerformanceSignals(BaseModel):
    """Deterministic production signals used to compute an automatic FSRS Rating."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_measure_type: TaskMeasureType
    modality: Literal["speaking", "writing"]
    produced_correctly_first_try: bool
    attempt_count: int = Field(ge=1)
    recast_shown: bool
    self_repaired_on_prompt: bool
    hint_used: bool
    used_in_novel_context: bool
    response_latency_ms: int = Field(ge=0)
    hesitation_ratio: float = Field(ge=0.0, le=1.0)
    edit_backtrack_count: int = Field(ge=0)
    ignore_latency_penalties: bool = False


class MemoryUnitState(BaseModel):
    """Compact memory projection evaluated by the declarative-to-procedural gate."""

    model_config = ConfigDict(extra="forbid")

    unit_id: UUID = Field(default_factory=uuid4)
    unit_type: Literal["error_node", "active_chunk"] = "error_node"
    memory_stage: MemoryStage = MemoryStage.DECLARATIVE
    feedback_state: str | None = "reformulation_verified"
    attempt_count: int = Field(default=0, ge=0)
    fsrs_state: int = Field(default=0, ge=0, le=3)
    stability: float = Field(default=0.0, ge=0.0)
    lapses: int = Field(default=0, ge=0)
    lapses_last_30d: int = Field(default=0, ge=0)
    reps: int = Field(default=0, ge=0)
    consecutive_clean_reviews: int = Field(default=0, ge=0)
    spontaneous_fr_successes: int = Field(default=0, ge=0)


class ReviewLogRecord(BaseModel):
    """Audit record persisted in review_logs for intraday idempotency and telemetry."""

    model_config = ConfigDict(extra="forbid")

    review_id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    unit_id: UUID
    rating: int = Field(ge=1, le=4)
    reviewed_at: datetime
    local_review_date: str
    is_canonical_daily_review: bool
    task_measure_type: TaskMeasureType
    modality: Literal["speaking", "writing"]
    stability_before: float = Field(ge=0.0)
    stability_after: float = Field(ge=0.0)
    difficulty_before: float = Field(ge=1.0, le=10.0)
    difficulty_after: float = Field(ge=1.0, le=10.0)
    fsrs_state_before: int = Field(ge=0, le=3)
    fsrs_state_after: int = Field(ge=0, le=3)
    elapsed_days: float = Field(default=0.0, ge=0.0)
    scheduled_days: float = Field(default=0.0, ge=0.0)

    @field_validator("reviewed_at")
    @classmethod
    def _normalize_reviewed_at(cls, value: datetime) -> datetime:
        normalized = _ensure_utc(value)
        assert normalized is not None
        return normalized
