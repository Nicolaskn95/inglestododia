"""Deterministic tests for the hint-first corrective feedback FSM and leak guard (Casos 1 & 2)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fsrs import Rating

from core.exceptions import InvalidStateTransitionError, UnchangedOrEmptyAttemptError
from core.gemini_client import AttemptVerificationResult
from features.feedback_loop.hint_guard import (
    compute_jaccard_token_overlap,
    compute_lexical_novelty_ratio,
)
from features.feedback_loop.schemas import (
    AllowedHintType,
    ErrorCategory,
    FeedbackState,
    ReformulationVerifiedResponse,
    Stage1PromptResponse,
    Stage2RecastResponse,
    SubmitAttemptRequest,
)
from features.feedback_loop.state_machine import FeedbackStateMachine
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.fsrs_scheduler.schemas import FSRSCardState
from features.fsrs_scheduler.service import FSRSSchedulerService
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import LearningUnitDocument, UnitType
from tests.conftest import FrozenClock, LeakingGeminiStub, make_unit_basis_vector


async def test_feedback_stage1_withholds_target_correction_and_blocks_leak(
    rag_repo: InMemoryMemoryRAGRepository,
    fsrs_adapter: PyFSRSSchedulerAdapter,
) -> None:
    """Caso 1 — Stage 1 withholds target_correction, blocks leaks, rejects empty/same attempts."""
    clock = FrozenClock(datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC))
    user_id = uuid4()

    error_node = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="Yesterday I go",
        original_span="Yesterday I go",
        target_correction="Yesterday I went",
        abstract_rule="simple past for finished past action",
        contrastive_explanation="Use simple past 'went' with the finished time marker 'yesterday'.",
        error_category=ErrorCategory.VERB_TENSE,
        noticed=True,
        feedback_state=FeedbackState.DETECTED,
        attempt_count=0,
        fsrs=FSRSCardState(due_at=clock.now_utc()),
        embedding_text=(
            "[verb_tense] gap: Yesterday I go | target: simple past | anchor: Yesterday I went"
        ),
        embedding=make_unit_basis_vector(0),
        created_at=clock.now_utc(),
        updated_at=clock.now_utc(),
    )
    await rag_repo.upsert_learning_unit(error_node)

    leaking_gemini = LeakingGeminiStub(
        leaked_hint_prompt="Remember to say 'Yesterday I went' because it happened yesterday."
    )
    fsrs_service = FSRSSchedulerService(
        scheduler=fsrs_adapter,
        clock=clock,
        review_log_store=rag_repo,
    )
    fsm = FeedbackStateMachine(
        repository=rag_repo,
        gemini_client=leaking_gemini,
        fsrs_service=fsrs_service,
        clock=clock,
    )

    # 1. Dispatch Stage 1 prompt -> detected -> prompted_attempt_1, attempt_count == 1
    stage1_response = await fsm.dispatch_stage1_prompt(user_id, error_node.unit_id)
    assert isinstance(stage1_response, Stage1PromptResponse)
    assert stage1_response.feedback_state == FeedbackState.PROMPTED
    assert stage1_response.attempt_count == 1
    assert fsm.hint_leak_intercepted_total == 1

    persisted_after_dispatch = await rag_repo.get_learning_unit(user_id, error_node.unit_id)
    assert persisted_after_dispatch is not None
    assert persisted_after_dispatch.feedback_state == FeedbackState.PROMPTED
    assert persisted_after_dispatch.attempt_count == 1

    # 2. Serialized payload structurally excludes target_correction and contrastive_explanation
    payload = stage1_response.model_dump()
    assert "target_correction" not in payload
    assert "contrastive_explanation" not in payload

    # 3. hint_type belongs strictly to the 3 allowed Lyster & Saito prompt categories
    assert payload["hint_type"] in {
        AllowedHintType.METALINGUISTIC_CLUE.value,
        AllowedHintType.CLARIFICATION_REQUEST.value,
        AllowedHintType.ELICITATION.value,
    }

    # 4. HintLeakGuard intercepted 'Yesterday I went' and substituted safe fallback template
    assert "went" not in payload["hint_prompt"].lower()

    # 5. Identical submission ("Yesterday I go") and whitespace-only ("   ") -> 422, state unchanged
    for bad_submission in ("Yesterday I go", "   "):
        with pytest.raises(UnchangedOrEmptyAttemptError) as exc_info:
            await fsm.submit_attempt(
                user_id,
                error_node.unit_id,
                SubmitAttemptRequest(submission=bad_submission),
            )
        assert exc_info.value.status_code == 422
        assert exc_info.value.code == "UNCHANGED_OR_EMPTY_ATTEMPT"

        persisted_after_reject = await rag_repo.get_learning_unit(user_id, error_node.unit_id)
        assert persisted_after_reject is not None
        assert persisted_after_reject.attempt_count == 1
        assert persisted_after_reject.feedback_state == FeedbackState.PROMPTED


async def test_error_node_cannot_resolve_from_recast_without_original_reformulation(
    rag_repo: InMemoryMemoryRAGRepository,
    fsrs_adapter: PyFSRSSchedulerAdapter,
) -> None:
    """Caso 2 — Recast unlocks at attempt 2, blocks direct resolve & literal copy."""
    clock = FrozenClock(datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC))
    user_id = uuid4()
    target_correction = "I have worked here since 2023."

    error_node = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="interview_prep",
        canonical_text="I work here since 2023.",
        original_span="I work here since 2023.",
        target_correction=target_correction,
        abstract_rule="present perfect with since for unfinished duration",
        contrastive_explanation=(
            "Use present perfect to connect an action starting in 2023 to the present."
        ),
        error_category=ErrorCategory.VERB_TENSE,
        noticed=True,
        feedback_state=FeedbackState.PROMPTED,
        attempt_count=1,
        last_hint_type=AllowedHintType.METALINGUISTIC_CLUE,
        last_hint_prompt=(
            "Check the verb tense: this action started in 2023 and still continues now."
        ),
        fsrs=FSRSCardState(due_at=clock.now_utc()),
        embedding_text="[verb_tense] gap: I work here since 2023 | target: present perfect",
        embedding=make_unit_basis_vector(1),
        created_at=clock.now_utc(),
        updated_at=clock.now_utc(),
    )
    await rag_repo.upsert_learning_unit(error_node)

    gemini_stub = LeakingGeminiStub(
        verification_queue=[
            # Attempt 1 fails Stage 1 self-repair
            AttemptVerificationResult(
                target_structure_fixed=False,
                meaning_coherent=True,
                feedback_note="Present continuous does not match 'since 2023' here.",
            ),
            # Valid original Stage 2 sentence passes verification
            AttemptVerificationResult(
                target_structure_fixed=True,
                meaning_coherent=True,
                feedback_note="Correctly applies present perfect + since in an original context.",
            ),
        ]
    )
    fsrs_service = FSRSSchedulerService(
        scheduler=fsrs_adapter,
        clock=clock,
        review_log_store=rag_repo,
    )
    fsm = FeedbackStateMachine(
        repository=rag_repo,
        gemini_client=gemini_stub,
        fsrs_service=fsrs_service,
        clock=clock,
        max_hint_rounds=1,
    )

    # 1. Failing attempt on the last (only) hint round -> transitions to recast_shown, attempt_count == 2, unlocks target
    recast_response = await fsm.submit_attempt(
        user_id,
        error_node.unit_id,
        SubmitAttemptRequest(submission="I am working here since 2023."),
    )
    assert isinstance(recast_response, Stage2RecastResponse)
    recast_payload = recast_response.model_dump()
    assert recast_payload["feedback_state"] == FeedbackState.RECAST_SHOWN.value
    assert recast_payload["attempt_count"] == 2
    assert recast_payload["target_correction"] == target_correction
    assert recast_payload["requires_original_sentence"] is True

    # 2. Forcing direct transition recast_shown -> resolved raises InvalidStateTransitionError
    with pytest.raises(InvalidStateTransitionError):
        FeedbackStateMachine.transition_state(FeedbackState.RECAST_SHOWN, FeedbackState.RESOLVED)
    # Also confirm hard blocks on skipping Stage 1 or resolving within Stage 1
    with pytest.raises(InvalidStateTransitionError):
        FeedbackStateMachine.transition_state(FeedbackState.DETECTED, FeedbackState.RECAST_SHOWN)
    with pytest.raises(InvalidStateTransitionError):
        FeedbackStateMachine.transition_state(
            FeedbackState.PROMPTED, FeedbackState.RESOLVED
        )

    # 3. Near-literal copy -> fails anti-copy guard, stays in recast_shown (attempt_count == 3)
    near_copy = "I have worked here since 2023"
    assert compute_lexical_novelty_ratio(near_copy, target_correction) < 0.40
    assert compute_jaccard_token_overlap(near_copy, target_correction) >= 0.70

    copy_response = await fsm.submit_attempt(
        user_id,
        error_node.unit_id,
        SubmitAttemptRequest(submission=near_copy),
    )
    assert isinstance(copy_response, Stage2RecastResponse)
    assert copy_response.feedback_state == FeedbackState.RECAST_SHOWN
    assert copy_response.attempt_count == 3

    persisted_after_copy = await rag_repo.get_learning_unit(user_id, error_node.unit_id)
    assert persisted_after_copy is not None
    assert persisted_after_copy.feedback_state == FeedbackState.RECAST_SHOWN
    assert persisted_after_copy.attempt_count == 3

    # 4. Valid original sentence -> reformulation_verified, self_repaired=False, Rating.Again (1)
    original_sentence = "My teammate has maintained this cluster since March."
    assert compute_lexical_novelty_ratio(original_sentence, target_correction) >= 0.40
    assert compute_jaccard_token_overlap(original_sentence, target_correction) < 0.70

    verified_response = await fsm.submit_attempt(
        user_id,
        error_node.unit_id,
        SubmitAttemptRequest(submission=original_sentence),
    )
    assert isinstance(verified_response, ReformulationVerifiedResponse)
    assert verified_response.feedback_state == FeedbackState.REFORMULATION_VERIFIED
    assert verified_response.self_repaired is False
    assert verified_response.fsrs_rating_applied == int(Rating.Again.value)

    persisted_final = await rag_repo.get_learning_unit(user_id, error_node.unit_id)
    assert persisted_final is not None
    assert persisted_final.feedback_state == FeedbackState.REFORMULATION_VERIFIED
    assert persisted_final.self_repaired is False
    assert persisted_final.user_anchor_sentence == original_sentence
