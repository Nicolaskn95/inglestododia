"""Cognitive telemetry aggregation service over unified FSRS/RAG learning units."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from core.clock import ClockPort
from features.feedback_loop.schemas import FeedbackState
from features.fsrs_scheduler.schemas import MemoryStage
from features.memory_rag.repository import MemoryRAGRepositoryPort
from features.memory_rag.schemas import UnitType
from features.session_orch.gamification import build_gamification_snapshot
from features.session_orch.schemas import Modality, SessionDocument
from features.session_orch.tab_adaptation import TAB_COMPASSIONATE_GRACE_DAYS
from features.telemetry.schemas import (
    DailyActiveVolumeDTO,
    MigrationBreakdownDTO,
    RecurringGapItemDTO,
    TelemetryOverviewResponse,
)


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class TelemetryService:
    """Computes procedural migration rate, 30d gap map, and daily active volume."""

    def __init__(self, repository: MemoryRAGRepositoryPort, clock: ClockPort) -> None:
        self._repository: MemoryRAGRepositoryPort = repository
        self._clock: ClockPort = clock

    async def get_overview(
        self,
        *,
        user_id: UUID,
        window_days: int,
        default_cefr_band: str,
        default_timezone: str,
    ) -> TelemetryOverviewResponse:
        """Assemble cognitive telemetry across learning_units, sessions, and gamification."""
        now_utc = _to_utc(self._clock.now_utc())
        profile = await self._repository.get_user_profile(user_id)
        cefr_band = (
            str(profile["cefr_band"])
            if profile and isinstance(profile.get("cefr_band"), str)
            else default_cefr_band
        )
        user_timezone = (
            str(profile["timezone"])
            if profile and isinstance(profile.get("timezone"), str)
            else default_timezone
        )
        tz = ZoneInfo(user_timezone)

        grace_days = (
            TAB_COMPASSIONATE_GRACE_DAYS
            if profile and profile.get("cognitive_profile") == "tab_support"
            else 0
        )

        raw_gamification = await self._repository.get_gamification(user_id)
        gamification = build_gamification_snapshot(
            raw_gamification,
            now_utc=now_utc,
            user_timezone=user_timezone,
            streak_grace_days=grace_days,
        )

        units = await self._repository.list_learning_units(user_id)
        procedural_count = sum(1 for u in units if u.memory_stage == MemoryStage.PROCEDURAL)
        declarative_count = sum(1 for u in units if u.memory_stage == MemoryStage.DECLARATIVE)
        total_units = procedural_count + declarative_count
        migration_rate_pct = round((procedural_count / total_units) * 100) if total_units > 0 else 0
        avg_stability = (
            round(sum(u.fsrs.stability for u in units) / len(units), 2) if units else 0.0
        )
        target_reached_count = sum(1 for u in units if u.fsrs.target_reached)

        migration = MigrationBreakdownDTO(
            total_units=total_units,
            procedural_units_count=procedural_count,
            declarative_units_count=declarative_count,
            migration_rate_pct=migration_rate_pct,
            avg_stability_days=avg_stability,
            target_reached_count=target_reached_count,
        )

        # Map recurring grammatical/lexical gaps over trailing window_days
        window_cutoff = now_utc - timedelta(days=window_days)
        gap_buckets: dict[str, list[tuple[int, bool, bool, float]]] = defaultdict(list)
        for unit in units:
            if unit.unit_type != UnitType.ERROR_NODE or unit.error_category is None:
                continue
            if (
                _to_utc(unit.updated_at) < window_cutoff
                and _to_utc(unit.created_at) < window_cutoff
            ):
                continue
            is_active = unit.feedback_state != FeedbackState.RESOLVED
            is_proc = unit.memory_stage == MemoryStage.PROCEDURAL
            gap_buckets[unit.error_category.value].append(
                (unit.occurrence_count, is_active, is_proc, unit.fsrs.difficulty)
            )

        recurring_gaps: list[RecurringGapItemDTO] = []
        for cat_name, entries in gap_buckets.items():
            occ_sum = sum(row[0] for row in entries)
            active_sum = sum(1 for row in entries if row[1])
            proc_sum = sum(1 for row in entries if row[2])
            avg_diff = round(sum(row[3] for row in entries) / len(entries), 2)
            recurring_gaps.append(
                RecurringGapItemDTO(
                    error_category=cat_name,
                    occurrence_count=occ_sum,
                    active_count=active_sum,
                    procedural_count=proc_sum,
                    avg_difficulty=avg_diff,
                )
            )
        recurring_gaps.sort(key=lambda g: (-g.occurrence_count, -g.active_count, g.error_category))

        # Daily active minutes across trailing min(window_days, 14) days
        chart_days = min(window_days, 14)
        today_local = now_utc.astimezone(tz).date()
        day_keys = [
            (today_local - timedelta(days=offset)).isoformat()
            for offset in range(chart_days - 1, -1, -1)
        ]
        daily_speaking_sec: dict[str, float] = defaultdict(float)
        daily_writing_sec: dict[str, float] = defaultdict(float)
        daily_sessions: dict[str, int] = defaultdict(int)
        daily_xp: dict[str, int] = defaultdict(int)

        raw_sessions = await self._repository.list_recent_sessions(user_id=user_id, limit=200)
        total_window_minutes = 0.0
        total_window_sessions = 0
        for raw in raw_sessions:
            sess = SessionDocument.model_validate(raw)
            sess_dt = _to_utc(sess.completed_at or sess.created_at)
            if sess_dt < window_cutoff:
                continue
            if (
                sess.status == "bootstrapped"
                and sess.turn_count == 0
                and not sess.completed_warmup_ids
            ):
                continue

            total_window_sessions += 1
            warmup_sec = len(sess.completed_warmup_ids) * 45.0
            active_sec = sess.active_production_seconds + warmup_sec
            if active_sec <= 0.0 and sess.status == "completed":
                active_sec = float(sess.time_allocation.total_seconds)
            total_window_minutes += active_sec / 60.0

            day_key = sess_dt.astimezone(tz).date().isoformat()
            if sess.modality == Modality.SPEAKING:
                daily_speaking_sec[day_key] += active_sec
            else:
                daily_writing_sec[day_key] += active_sec
            daily_sessions[day_key] += 1
            daily_xp[day_key] += sess.xp_earned

        daily_volume = [
            DailyActiveVolumeDTO(
                local_date=day_str,
                active_minutes=round(
                    (daily_speaking_sec[day_str] + daily_writing_sec[day_str]) / 60.0, 2
                ),
                speaking_minutes=round(daily_speaking_sec[day_str] / 60.0, 2),
                writing_minutes=round(daily_writing_sec[day_str] / 60.0, 2),
                sessions_count=daily_sessions[day_str],
                xp_earned=daily_xp[day_str],
            )
            for day_str in day_keys
        ]

        return TelemetryOverviewResponse(
            window_days=window_days,
            user_id=user_id,
            cefr_band=cefr_band,
            migration=migration,
            recurring_gaps_30d=recurring_gaps,
            daily_active_minutes=daily_volume,
            total_active_minutes_window=round(total_window_minutes, 2),
            total_sessions_window=total_window_sessions,
            gamification=gamification,
        )
