"""Deterministic tests for FSRS automatic rating mapping and intraday idempotency (Caso 3)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fsrs import Rating

from features.fsrs_scheduler.rating_mapper import (
    compute_fsrs_rating,
    is_automatic_fluency,
    is_high_friction,
)
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.fsrs_scheduler.schemas import (
    FSRSCardState,
    PerformanceSignals,
    TaskMeasureType,
)
from features.fsrs_scheduler.service import FSRSSchedulerService, InMemoryReviewLogStore
from tests.conftest import FrozenClock


async def test_fsrs_automatic_rating_matrix_and_same_day_idempotency(
    fsrs_adapter: PyFSRSSchedulerAdapter,
) -> None:
    """Caso 3 — Automatic FSRS rating precedence matrix and same-day canonical idempotency."""
    clock = FrozenClock(datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC))

    # 1. recast_shown=True -> Rating.Again (1) even if other flags look clean
    recast_signals = PerformanceSignals(
        task_measure_type=TaskMeasureType.FR,
        modality="speaking",
        produced_correctly_first_try=False,
        attempt_count=2,
        recast_shown=True,
        self_repaired_on_prompt=False,
        hint_used=True,
        used_in_novel_context=True,
        response_latency_ms=1000,
        hesitation_ratio=0.05,
        edit_backtrack_count=0,
    )
    assert compute_fsrs_rating(recast_signals) == Rating.Again
    assert int(compute_fsrs_rating(recast_signals).value) == 1

    # 2. Failed first try but self-repaired on Stage 1 prompt -> Rating.Hard (2)
    stage1_self_repair_signals = PerformanceSignals(
        task_measure_type=TaskMeasureType.FR,
        modality="speaking",
        produced_correctly_first_try=False,
        attempt_count=1,
        recast_shown=False,
        self_repaired_on_prompt=True,
        hint_used=True,
        used_in_novel_context=True,
        response_latency_ms=1500,
        hesitation_ratio=0.10,
        edit_backtrack_count=0,
    )
    assert compute_fsrs_rating(stage1_self_repair_signals) == Rating.Hard
    assert int(compute_fsrs_rating(stage1_self_repair_signals).value) == 2

    # 3. First try correct under high speaking friction -> Rating.Hard (2)
    high_friction_speaking_signals = PerformanceSignals(
        task_measure_type=TaskMeasureType.FR,
        modality="speaking",
        produced_correctly_first_try=True,
        attempt_count=1,
        recast_shown=False,
        self_repaired_on_prompt=False,
        hint_used=False,
        used_in_novel_context=True,
        response_latency_ms=4200,
        hesitation_ratio=0.35,
        edit_backtrack_count=0,
    )
    assert is_high_friction(high_friction_speaking_signals) is True
    assert compute_fsrs_rating(high_friction_speaking_signals) == Rating.Hard

    # 4. First try correct on CR task (Block 1 warmup) -> Rating.Good (3), Easy strictly blocked
    cr_fast_signals = PerformanceSignals(
        task_measure_type=TaskMeasureType.CR,
        modality="speaking",
        produced_correctly_first_try=True,
        attempt_count=1,
        recast_shown=False,
        self_repaired_on_prompt=False,
        hint_used=False,
        used_in_novel_context=True,
        response_latency_ms=800,
        hesitation_ratio=0.0,
        edit_backtrack_count=0,
    )
    assert is_automatic_fluency(cr_fast_signals) is True
    assert compute_fsrs_rating(cr_fast_signals) == Rating.Good
    assert int(compute_fsrs_rating(cr_fast_signals).value) == 3

    # 5. First try correct on FR task in novel context with automatic fluency -> Rating.Easy (4)
    fr_automatic_signals = PerformanceSignals(
        task_measure_type=TaskMeasureType.FR,
        modality="speaking",
        produced_correctly_first_try=True,
        attempt_count=1,
        recast_shown=False,
        self_repaired_on_prompt=False,
        hint_used=False,
        used_in_novel_context=True,
        response_latency_ms=900,
        hesitation_ratio=0.05,
        edit_backtrack_count=0,
    )
    assert is_automatic_fluency(fr_automatic_signals) is True
    assert compute_fsrs_rating(fr_automatic_signals) == Rating.Easy
    assert int(compute_fsrs_rating(fr_automatic_signals).value) == 4

    # 6. Same-day idempotency: 12:00Z (canonical) vs 18:00Z (non-canonical) on same local civil day
    log_store = InMemoryReviewLogStore()
    service = FSRSSchedulerService(
        scheduler=fsrs_adapter,
        clock=clock,
        review_log_store=log_store,
    )
    user_id = uuid4()
    unit_id = uuid4()
    initial_card = FSRSCardState(due_at=clock.now_utc())

    first_result = await service.record_review(
        user_id=user_id,
        unit_id=unit_id,
        card_state=initial_card,
        signals=fr_automatic_signals,
        user_timezone="America/Sao_Paulo",
    )
    assert first_result.is_canonical_daily_review is True
    assert first_result.review_log.is_canonical_daily_review is True
    assert first_result.rating_applied == int(Rating.Easy.value)
    assert first_result.card_state.stability > 0.0
    assert first_result.card_state.reps == 1

    # Advance 6 hours (18:00Z -> still 2026-12-02 in UTC and America/Sao_Paulo)
    clock.advance(timedelta(hours=6))
    second_result = await service.record_review(
        user_id=user_id,
        unit_id=unit_id,
        card_state=first_result.card_state,
        signals=recast_signals,
        user_timezone="America/Sao_Paulo",
    )
    assert second_result.is_canonical_daily_review is False
    assert second_result.review_log.is_canonical_daily_review is False
    assert second_result.card_state.stability == first_result.card_state.stability
    assert second_result.card_state.difficulty == first_result.card_state.difficulty
    assert second_result.card_state.reps == first_result.card_state.reps
    assert second_result.card_state.lapses == first_result.card_state.lapses
    assert second_result.card_state.due_at == first_result.card_state.due_at
    assert len(log_store.logs) == 2
    assert log_store.logs[0].local_review_date == log_store.logs[1].local_review_date


@pytest.mark.parametrize(
    ("signals", "expected"),
    [
        # Writing high friction via edit_backtrack_count >= 3 -> Hard
        (
            PerformanceSignals(
                task_measure_type=TaskMeasureType.FR,
                modality="writing",
                produced_correctly_first_try=True,
                attempt_count=1,
                recast_shown=False,
                self_repaired_on_prompt=False,
                hint_used=False,
                used_in_novel_context=True,
                response_latency_ms=2000,
                hesitation_ratio=0.0,
                edit_backtrack_count=3,
            ),
            Rating.Hard,
        ),
        # Writing automatic fluency in novel FR context -> Easy
        (
            PerformanceSignals(
                task_measure_type=TaskMeasureType.FR,
                modality="writing",
                produced_correctly_first_try=True,
                attempt_count=1,
                recast_shown=False,
                self_repaired_on_prompt=False,
                hint_used=False,
                used_in_novel_context=True,
                response_latency_ms=2500,
                hesitation_ratio=0.0,
                edit_backtrack_count=0,
            ),
            Rating.Easy,
        ),
        # First-try with hint active -> Hard
        (
            PerformanceSignals(
                task_measure_type=TaskMeasureType.FR,
                modality="writing",
                produced_correctly_first_try=True,
                attempt_count=1,
                recast_shown=False,
                self_repaired_on_prompt=False,
                hint_used=True,
                used_in_novel_context=True,
                response_latency_ms=1000,
                hesitation_ratio=0.0,
                edit_backtrack_count=0,
            ),
            Rating.Hard,
        ),
        # First-try FR in familiar context (used_in_novel_context=False) -> Good (not Easy)
        (
            PerformanceSignals(
                task_measure_type=TaskMeasureType.FR,
                modality="speaking",
                produced_correctly_first_try=True,
                attempt_count=1,
                recast_shown=False,
                self_repaired_on_prompt=False,
                hint_used=False,
                used_in_novel_context=False,
                response_latency_ms=900,
                hesitation_ratio=0.02,
                edit_backtrack_count=0,
            ),
            Rating.Good,
        ),
    ],
)
def test_fsrs_rating_writing_and_boundary_cases(
    signals: PerformanceSignals,
    expected: Rating,
) -> None:
    """Verify writing friction/fluency thresholds, hint penalty, and novel-context Easy gate."""
    assert compute_fsrs_rating(signals) == expected


def test_fsrs_initial_difficulty_low_salience_penalty() -> None:
    """Low-salience forms (bound/contracted/homophonous) receive deterministic +1.0 D0 penalty."""
    baseline = FSRSSchedulerService.compute_initial_difficulty(
        neighbor_difficulties=[5.0, 6.0, 7.0],
        salience_level="salient",
    )
    contracted = FSRSSchedulerService.compute_initial_difficulty(
        neighbor_difficulties=[5.0, 6.0, 7.0],
        salience_level="contracted",
    )
    capped = FSRSSchedulerService.compute_initial_difficulty(
        neighbor_difficulties=[9.5, 9.8, 10.0],
        salience_level="bound",
    )
    assert baseline == pytest.approx(6.0)
    assert contracted == pytest.approx(7.0)
    assert capped == pytest.approx(10.0)
