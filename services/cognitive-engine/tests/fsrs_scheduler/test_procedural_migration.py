"""Deterministic tests for declarative -> procedural migration and lapse demotion (Caso 4)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fsrs import Rating

from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.feedback_loop.state_machine import FeedbackStateMachine
from features.fsrs_scheduler.procedural_gate import (
    apply_lapse_demotion,
    evaluate_memory_stage,
)
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.fsrs_scheduler.schemas import (
    FSRSCardState,
    MemoryStage,
    MemoryUnitState,
    PerformanceSignals,
    TaskMeasureType,
)
from features.fsrs_scheduler.service import FSRSSchedulerService
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import LearningUnitDocument, UnitType
from tests.conftest import FrozenClock, LeakingGeminiStub, make_unit_basis_vector


def _make_memory_unit_state(
    *,
    stability: float,
    lapses: int,
    reps: int,
    fsrs_state: int = 2,
    spontaneous_fr_successes: int = 1,
    consecutive_clean_reviews: int = 3,
    lapses_last_30d: int = 0,
    memory_stage: MemoryStage = MemoryStage.DECLARATIVE,
    feedback_state: str = FeedbackState.REFORMULATION_VERIFIED.value,
) -> MemoryUnitState:
    return MemoryUnitState(
        unit_type="error_node",
        memory_stage=memory_stage,
        feedback_state=feedback_state,
        attempt_count=1,
        fsrs_state=fsrs_state,
        stability=stability,
        lapses=lapses,
        lapses_last_30d=lapses_last_30d,
        reps=reps,
        consecutive_clean_reviews=consecutive_clean_reviews,
        spontaneous_fr_successes=spontaneous_fr_successes,
    )


async def test_procedural_memory_migration_boundaries_and_lapse_demotion(
    rag_repo: InMemoryMemoryRAGRepository,
    fsrs_adapter: PyFSRSSchedulerAdapter,
) -> None:
    """Caso 4 — Stability/lapses/reps/FR boundaries, promotion to resolved, and lapse demotion."""
    # 1. stability=20.99 (< 21.0) -> stays declarative
    below_stability = _make_memory_unit_state(
        stability=20.99,
        lapses=0,
        reps=3,
        fsrs_state=2,
        spontaneous_fr_successes=1,
    )
    assert evaluate_memory_stage(below_stability) == MemoryStage.DECLARATIVE
    assert evaluate_memory_stage(below_stability).value == "declarative"

    # 2. lapses=1 with stability=21.0 and consecutive_clean_reviews=2 -> blocked by lapses > 0
    with_lapse = _make_memory_unit_state(
        stability=21.0,
        lapses=1,
        reps=3,
        fsrs_state=2,
        spontaneous_fr_successes=1,
        consecutive_clean_reviews=2,
    )
    assert evaluate_memory_stage(with_lapse) == MemoryStage.DECLARATIVE

    # 3. reps=2 (< 3) -> blocked
    low_reps = _make_memory_unit_state(
        stability=21.0,
        lapses=0,
        reps=2,
        fsrs_state=2,
        spontaneous_fr_successes=1,
    )
    assert evaluate_memory_stage(low_reps) == MemoryStage.DECLARATIVE

    # 4. spontaneous_fr_successes=0 -> blocked (cannot promote via CR drills alone)
    no_fr_success = _make_memory_unit_state(
        stability=21.0,
        lapses=0,
        reps=3,
        fsrs_state=2,
        spontaneous_fr_successes=0,
    )
    assert evaluate_memory_stage(no_fr_success) == MemoryStage.DECLARATIVE

    # 5. Exact boundary met -> procedural AND transitions reformulation_verified -> resolved
    eligible_unit = _make_memory_unit_state(
        stability=21.0,
        lapses=0,
        reps=3,
        fsrs_state=2,
        spontaneous_fr_successes=1,
    )
    assert evaluate_memory_stage(eligible_unit) == MemoryStage.PROCEDURAL
    assert evaluate_memory_stage(eligible_unit).value == "procedural"

    clock = FrozenClock(datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC))
    user_id = uuid4()
    persisted_error = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="responsible for",
        original_span="responsible of",
        target_correction="responsible for",
        error_category=ErrorCategory.PREPOSITION,
        noticed=True,
        feedback_state=FeedbackState.REFORMULATION_VERIFIED,
        attempt_count=1,
        memory_stage=MemoryStage.DECLARATIVE,
        spontaneous_fr_successes=1,
        consecutive_clean_reviews=3,
        lapses_last_30d=0,
        fsrs=FSRSCardState(
            due_at=clock.now_utc() + timedelta(days=21),
            stability=21.0,
            difficulty=4.5,
            reps=3,
            lapses=0,
            fsrs_state=2,
            last_review_at=clock.now_utc() - timedelta(days=5),
        ),
        embedding_text="[preposition] gap: responsible of | target: responsible for",
        embedding=make_unit_basis_vector(2),
        created_at=clock.now_utc() - timedelta(days=25),
        updated_at=clock.now_utc() - timedelta(days=5),
    )
    await rag_repo.upsert_learning_unit(persisted_error)

    fsrs_service = FSRSSchedulerService(
        scheduler=fsrs_adapter,
        clock=clock,
        review_log_store=rag_repo,
    )
    fsm = FeedbackStateMachine(
        repository=rag_repo,
        gemini_client=LeakingGeminiStub(),
        fsrs_service=fsrs_service,
        clock=clock,
    )

    promoted = await fsm.promote_if_procedural(
        user_id=user_id,
        error_node_id=persisted_error.unit_id,
        delta_t_days=1.0,
    )
    assert promoted.memory_stage == MemoryStage.PROCEDURAL
    assert promoted.feedback_state == FeedbackState.RESOLVED

    # 6. Subsequent Rating.Again (1) -> demotes to declarative, zeroes streak, reopens detected
    demoted_state = apply_lapse_demotion(promoted.to_memory_unit_state())
    assert demoted_state.memory_stage == MemoryStage.DECLARATIVE
    assert demoted_state.consecutive_clean_reviews == 0
    assert demoted_state.feedback_state == FeedbackState.DETECTED.value
    assert demoted_state.attempt_count == 0

    lapse_signals = PerformanceSignals(
        task_measure_type=TaskMeasureType.FR,
        modality="speaking",
        produced_correctly_first_try=False,
        attempt_count=2,
        recast_shown=True,
        self_repaired_on_prompt=False,
        hint_used=True,
        used_in_novel_context=True,
        response_latency_ms=2500,
        hesitation_ratio=0.15,
        edit_backtrack_count=0,
    )
    review_result = await fsrs_service.record_review(
        user_id=user_id,
        unit_id=promoted.unit_id,
        card_state=promoted.fsrs,
        signals=lapse_signals,
        rating_override=Rating.Again,
        unit_state=promoted.to_memory_unit_state(),
    )
    assert review_result.demoted is True
    assert review_result.memory_stage == MemoryStage.DECLARATIVE
    assert review_result.card_state.lapses == 1


def test_procedural_recovery_path_after_prior_lapse() -> None:
    """Verify post-lapse recovery requires stability>=30d, 0 lapses in 30d, >=4 clean, >=2 FR."""
    still_recovering = _make_memory_unit_state(
        stability=29.99,
        lapses=1,
        reps=6,
        fsrs_state=2,
        lapses_last_30d=0,
        consecutive_clean_reviews=4,
        spontaneous_fr_successes=2,
    )
    assert evaluate_memory_stage(still_recovering) == MemoryStage.DECLARATIVE

    recovered = _make_memory_unit_state(
        stability=30.0,
        lapses=1,
        reps=6,
        fsrs_state=2,
        lapses_last_30d=0,
        consecutive_clean_reviews=4,
        spontaneous_fr_successes=2,
    )
    assert evaluate_memory_stage(recovered) == MemoryStage.PROCEDURAL
