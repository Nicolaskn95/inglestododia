"""Pydantic v2 contracts for Cognitive Telemetry overview (PRD RF-05)."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from features.session_orch.schemas import GamificationSnapshot


class MigrationBreakdownDTO(BaseModel):
    """Declarative vs. procedural memory migration summary."""

    model_config = ConfigDict(extra="forbid")

    total_units: int = Field(ge=0)
    procedural_units_count: int = Field(ge=0)
    declarative_units_count: int = Field(ge=0)
    migration_rate_pct: int = Field(ge=0, le=100)
    avg_stability_days: float = Field(ge=0.0)
    target_reached_count: int = Field(ge=0)


class RecurringGapItemDTO(BaseModel):
    """30-day error category recurrence breakdown."""

    model_config = ConfigDict(extra="forbid")

    error_category: str
    occurrence_count: int = Field(ge=0)
    active_count: int = Field(ge=0)
    procedural_count: int = Field(ge=0)
    avg_difficulty: float = Field(ge=0.0, le=10.0)


class DailyActiveVolumeDTO(BaseModel):
    """Daily active production volume in the user's local timezone."""

    model_config = ConfigDict(extra="forbid")

    local_date: str
    active_minutes: float = Field(ge=0.0)
    speaking_minutes: float = Field(ge=0.0)
    writing_minutes: float = Field(ge=0.0)
    sessions_count: int = Field(ge=0)
    xp_earned: int = Field(ge=0)


class TelemetryOverviewResponse(BaseModel):
    """Complete cognitive telemetry payload powering the dashboard."""

    model_config = ConfigDict(extra="forbid")

    window_days: int = Field(ge=7, le=90)
    user_id: UUID
    cefr_band: str
    migration: MigrationBreakdownDTO
    recurring_gaps_30d: list[RecurringGapItemDTO] = Field(default_factory=list)
    daily_active_minutes: list[DailyActiveVolumeDTO] = Field(default_factory=list)
    total_active_minutes_window: float = Field(ge=0.0)
    total_sessions_window: int = Field(ge=0)
    gamification: GamificationSnapshot
