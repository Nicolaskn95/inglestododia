"""FSRS Scheduler domain service: intraday idempotency, D0 salience penalty, and reviews."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from fsrs import Rating
from pydantic import BaseModel, ConfigDict

from core.clock import ClockPort
from features.fsrs_scheduler.procedural_gate import (
    apply_lapse_demotion,
    evaluate_memory_stage,
)
from features.fsrs_scheduler.rating_mapper import compute_fsrs_rating
from features.fsrs_scheduler.scheduler_port import FSRSSchedulerPort
from features.fsrs_scheduler.schemas import (
    FSRSCardState,
    MemoryStage,
    MemoryUnitState,
    PerformanceSignals,
    ReviewLogRecord,
)

LOW_SALIENCE_LEVELS: frozenset[str] = frozenset({"bound", "contracted", "homophonous"})


class ReviewLogStorePort(Protocol):
    """Minimal persistence contract for intraday canonical review checks."""

    async def has_canonical_review_on_date(
        self,
        user_id: UUID,
        unit_id: UUID,
        local_review_date: str,
    ) -> bool:
        """Return True if a canonical review already exists for (user_id, unit_id, local_date)."""
        ...

    async def save_review_log(self, log: ReviewLogRecord) -> None:
        """Persist a canonical or non-canonical review log entry."""
        ...


class InMemoryReviewLogStore:
    """In-memory review log store used when FSRSSchedulerService runs standalone in tests."""

    def __init__(self) -> None:
        self._logs: list[ReviewLogRecord] = []

    @property
    def logs(self) -> list[ReviewLogRecord]:
        """Return all persisted review logs."""
        return list(self._logs)

    async def has_canonical_review_on_date(
        self,
        user_id: UUID,
        unit_id: UUID,
        local_review_date: str,
    ) -> bool:
        """Check whether a canonical review was already logged for the same local civil date."""
        return any(
            log.user_id == user_id
            and log.unit_id == unit_id
            and log.local_review_date == local_review_date
            and log.is_canonical_daily_review
            for log in self._logs
        )

    async def save_review_log(self, log: ReviewLogRecord) -> None:
        """Append the review log record."""
        self._logs.append(log)


class ReviewExecutionResult(BaseModel):
    """Result returned by FSRSSchedulerService after evaluating a review interaction."""

    model_config = ConfigDict(extra="forbid")

    card_state: FSRSCardState
    review_log: ReviewLogRecord
    rating_applied: int
    is_canonical_daily_review: bool
    memory_stage: MemoryStage = MemoryStage.DECLARATIVE
    demoted: bool = False


class FSRSSchedulerService:
    """Orchestrates automatic FSRS reviews with intraday idempotency and salience D0 rules."""

    def __init__(
        self,
        scheduler: FSRSSchedulerPort,
        clock: ClockPort,
        review_log_store: ReviewLogStorePort | None = None,
    ) -> None:
        self._scheduler: FSRSSchedulerPort = scheduler
        self._clock: ClockPort = clock
        self._review_log_store: ReviewLogStorePort = review_log_store or InMemoryReviewLogStore()

    @property
    def scheduler(self) -> FSRSSchedulerPort:
        """Expose underlying scheduler port (e.g., for fsrs_factor / fsrs_decay)."""
        return self._scheduler

    @staticmethod
    def compute_local_review_date(now_utc: datetime, user_timezone: str) -> str:
        """Convert a UTC datetime to the user's local ISO civil date (YYYY-MM-DD)."""
        utc_dt = now_utc.replace(tzinfo=UTC) if now_utc.tzinfo is None else now_utc.astimezone(UTC)
        local_dt = utc_dt.astimezone(ZoneInfo(user_timezone))
        return local_dt.date().isoformat()

    @staticmethod
    def compute_initial_difficulty(
        neighbor_difficulties: Sequence[float] = (),
        *,
        salience_level: str = "salient",
        default_d0: float = 5.0,
    ) -> float:
        """Compute cold-start D0 with semantic neighbor averaging and low-salience +1.0 penalty."""
        if len(neighbor_difficulties) >= 3:
            avg_neighbor = sum(neighbor_difficulties) / len(neighbor_difficulties)
            d0 = max(1.0, min(10.0, avg_neighbor))
        else:
            d0 = max(1.0, min(10.0, default_d0))

        if salience_level in LOW_SALIENCE_LEVELS:
            d0 = min(10.0, d0 + 1.0)
        return d0

    async def record_review(
        self,
        *,
        user_id: UUID,
        unit_id: UUID,
        card_state: FSRSCardState,
        signals: PerformanceSignals,
        user_timezone: str = "America/Sao_Paulo",
        rating_override: Rating | None = None,
        salience_level: str = "salient",
        neighbor_difficulties: Sequence[float] = (),
        unit_state: MemoryUnitState | None = None,
    ) -> ReviewExecutionResult:
        """Record a productive review while enforcing intraday canonical idempotency."""
        rating = rating_override if rating_override is not None else compute_fsrs_rating(signals)
        rating_int = int(rating.value if hasattr(rating, "value") else rating)

        now_utc = self._clock.now_utc()
        local_date = self.compute_local_review_date(now_utc, user_timezone)
        already_reviewed_today = await self._review_log_store.has_canonical_review_on_date(
            user_id=user_id,
            unit_id=unit_id,
            local_review_date=local_date,
        )

        if already_reviewed_today:
            # Non-canonical intraday review: preserve stability/difficulty/reps/lapses bit-for-bit.
            non_canonical_log = ReviewLogRecord(
                user_id=user_id,
                unit_id=unit_id,
                rating=rating_int,
                reviewed_at=now_utc,
                local_review_date=local_date,
                is_canonical_daily_review=False,
                task_measure_type=signals.task_measure_type,
                modality=signals.modality,
                stability_before=card_state.stability,
                stability_after=card_state.stability,
                difficulty_before=card_state.difficulty,
                difficulty_after=card_state.difficulty,
                fsrs_state_before=card_state.fsrs_state,
                fsrs_state_after=card_state.fsrs_state,
                elapsed_days=card_state.elapsed_days,
                scheduled_days=card_state.scheduled_days,
            )
            await self._review_log_store.save_review_log(non_canonical_log)
            current_stage = (
                unit_state.memory_stage if unit_state is not None else MemoryStage.DECLARATIVE
            )
            return ReviewExecutionResult(
                card_state=card_state.model_copy(deep=True),
                review_log=non_canonical_log,
                rating_applied=rating_int,
                is_canonical_daily_review=False,
                memory_stage=current_stage,
                demoted=False,
            )

        updated_card = self._scheduler.review_card(card_state, rating, now_utc)
        if card_state.reps == 0 and (
            len(neighbor_difficulties) >= 3 or salience_level in LOW_SALIENCE_LEVELS
        ):
            adjusted_d0 = self.compute_initial_difficulty(
                neighbor_difficulties=neighbor_difficulties,
                salience_level=salience_level,
                default_d0=updated_card.difficulty,
            )
            updated_card = updated_card.model_copy(update={"difficulty": adjusted_d0})

        canonical_log = ReviewLogRecord(
            user_id=user_id,
            unit_id=unit_id,
            rating=rating_int,
            reviewed_at=now_utc,
            local_review_date=local_date,
            is_canonical_daily_review=True,
            task_measure_type=signals.task_measure_type,
            modality=signals.modality,
            stability_before=card_state.stability,
            stability_after=updated_card.stability,
            difficulty_before=card_state.difficulty,
            difficulty_after=updated_card.difficulty,
            fsrs_state_before=card_state.fsrs_state,
            fsrs_state_after=updated_card.fsrs_state,
            elapsed_days=updated_card.elapsed_days,
            scheduled_days=updated_card.scheduled_days,
        )
        await self._review_log_store.save_review_log(canonical_log)

        demoted = False
        memory_stage = MemoryStage.DECLARATIVE
        if unit_state is not None:
            if rating == Rating.Again and unit_state.memory_stage == MemoryStage.PROCEDURAL:
                demoted_state = apply_lapse_demotion(unit_state)
                memory_stage = demoted_state.memory_stage
                demoted = True
            else:
                clean_reviews = (
                    unit_state.consecutive_clean_reviews + 1 if rating_int in (3, 4) else 0
                )
                fr_successes = unit_state.spontaneous_fr_successes + (
                    1 if (signals.task_measure_type.value == "FR" and rating_int in (3, 4)) else 0
                )
                projected = unit_state.model_copy(
                    update={
                        "fsrs_state": updated_card.fsrs_state,
                        "stability": updated_card.stability,
                        "lapses": updated_card.lapses,
                        "reps": updated_card.reps,
                        "consecutive_clean_reviews": clean_reviews,
                        "spontaneous_fr_successes": fr_successes,
                    }
                )
                memory_stage = evaluate_memory_stage(projected)

        return ReviewExecutionResult(
            card_state=updated_card,
            review_log=canonical_log,
            rating_applied=rating_int,
            is_canonical_daily_review=True,
            memory_stage=memory_stage,
            demoted=demoted,
        )
