"""2-step corrective feedback state machine with 4-layer backend guardrails (§1.1–§1.4)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fsrs import Rating

from core.clock import ClockPort
from core.exceptions import (
    InvalidStateTransitionError,
    ResourceNotFoundError,
    UnchangedOrEmptyAttemptError,
)
from core.gemini_client import GeminiPort
from features.feedback_loop.hint_guard import (
    assert_no_target_leak_in_payload,
    compute_jaccard_token_overlap,
    compute_lexical_novelty_ratio,
    normalize_text,
    sanitize_hint_prompt_with_audit,
    tokenize_normalized,
)
from features.feedback_loop.schemas import (
    AllowedHintType,
    ErrorCategory,
    FeedbackState,
    FeedbackTurnResponse,
    ReformulationVerifiedResponse,
    Stage1PromptResponse,
    Stage2RecastResponse,
    SubmitAttemptRequest,
)
from features.fsrs_scheduler.procedural_gate import evaluate_memory_stage
from features.fsrs_scheduler.schemas import (
    MemoryStage,
    PerformanceSignals,
    TaskMeasureType,
)
from features.fsrs_scheduler.service import FSRSSchedulerService
from features.memory_rag.repository import MemoryRAGRepositoryPort
from features.memory_rag.schemas import LearningUnitDocument, UnitType

MIN_STAGE2_NOVELTY_RATIO: float = 0.40
MAX_STAGE2_JACCARD_OVERLAP: float = 0.70
MIN_STAGE2_TOKEN_COUNT: int = 5
MIN_STAGE1_TOKEN_COUNT: int = 2

ALLOWED_TRANSITIONS: dict[FeedbackState, frozenset[FeedbackState]] = {
    FeedbackState.DETECTED: frozenset({FeedbackState.PROMPTED_ATTEMPT_1}),
    FeedbackState.PROMPTED_ATTEMPT_1: frozenset(
        {FeedbackState.REFORMULATION_VERIFIED, FeedbackState.RECAST_SHOWN}
    ),
    FeedbackState.RECAST_SHOWN: frozenset({FeedbackState.REFORMULATION_VERIFIED}),
    FeedbackState.REFORMULATION_VERIFIED: frozenset(
        {FeedbackState.RESOLVED, FeedbackState.DETECTED}
    ),
    FeedbackState.RESOLVED: frozenset({FeedbackState.DETECTED}),
}


def transition_state(current: FeedbackState, target: FeedbackState) -> FeedbackState:
    """Validate an ErrorNode FSM transition, raising InvalidStateTransitionError if forbidden."""
    allowed_targets = ALLOWED_TRANSITIONS.get(current, frozenset())
    if target not in allowed_targets:
        raise InvalidStateTransitionError(
            f"Forbidden ErrorNode state transition: '{current.value}' -> '{target.value}'.",
            details={"from_state": current.value, "to_state": target.value},
        )
    return target


def select_hint_type(
    error_category: ErrorCategory,
    modality: Literal["speaking", "writing"],
    occurrence_count: int,
) -> AllowedHintType:
    """Deterministically pick Stage 1 hint_type from the 3 allowed Lyster & Saito moves."""
    if error_category == ErrorCategory.LEXICAL_COLLOCATION:
        return AllowedHintType.ELICITATION
    if error_category == ErrorCategory.MORPHOLOGICAL_INFLECTION and occurrence_count <= 1:
        return AllowedHintType.ELICITATION
    if (
        modality == "speaking"
        and occurrence_count <= 1
        and error_category
        in {
            ErrorCategory.VERB_TENSE,
            ErrorCategory.PREPOSITION,
            ErrorCategory.PRONUNCIATION_INTELLIGIBILITY,
        }
    ):
        return AllowedHintType.CLARIFICATION_REQUEST
    return AllowedHintType.METALINGUISTIC_CLUE


def _safe_contrastive_explanation(unit: LearningUnitDocument) -> str:
    raw = unit.contrastive_explanation.strip()
    if not raw:
        cat_label = (
            unit.error_category.value.replace("_", " ") if unit.error_category else "structure"
        )
        raw = (
            f"Use '{unit.target_correction}' to match natural English {cat_label} for this context."
        )
    return raw[:220]


class FeedbackStateMachine:
    """Enforces 2-step corrective feedback (Prompt -> Recast -> Original Reformulation)."""

    def __init__(
        self,
        repository: MemoryRAGRepositoryPort,
        gemini_client: GeminiPort,
        fsrs_service: FSRSSchedulerService,
        clock: ClockPort,
    ) -> None:
        self._repository: MemoryRAGRepositoryPort = repository
        self._gemini_client: GeminiPort = gemini_client
        self._fsrs_service: FSRSSchedulerService = fsrs_service
        self._clock: ClockPort = clock
        self.hint_leak_intercepted_total: int = 0

    @staticmethod
    def transition_state(current: FeedbackState, target: FeedbackState) -> FeedbackState:
        """Validate a state transition against ALLOWED_TRANSITIONS."""
        return transition_state(current, target)

    async def _require_error_node(
        self,
        user_id: UUID,
        error_node_id: UUID,
    ) -> LearningUnitDocument:
        unit = await self._repository.get_learning_unit(user_id=user_id, unit_id=error_node_id)
        if unit is None or unit.unit_type != UnitType.ERROR_NODE:
            raise ResourceNotFoundError(
                f"ErrorNode '{error_node_id}' was not found.",
                details={"error_node_id": str(error_node_id)},
            )
        return unit

    async def dispatch_stage1_prompt(
        self,
        user_id: UUID,
        error_node_id: UUID,
        *,
        modality: Literal["speaking", "writing"] = "writing",
    ) -> Stage1PromptResponse:
        """Transition detected -> prompted_attempt_1 and emit leak-guarded Stage1PromptResponse."""
        unit = await self._require_error_node(user_id, error_node_id)
        current_state = unit.feedback_state or FeedbackState.DETECTED
        transition_state(current_state, FeedbackState.PROMPTED_ATTEMPT_1)

        if unit.attempt_count != 0:
            raise InvalidStateTransitionError(
                "Stage 1 prompt can only be dispatched when attempt_count == 0.",
                details={"attempt_count": unit.attempt_count},
            )

        assert unit.error_category is not None
        hint_type = select_hint_type(
            error_category=unit.error_category,
            modality=modality,
            occurrence_count=unit.occurrence_count,
        )

        context_sentence = unit.context_examples[-1] if unit.context_examples else ""
        raw_hint = await self._gemini_client.generate_stage1_hint(
            original_span=unit.original_span,
            target_correction=unit.target_correction,
            error_category=unit.error_category.value,
            hint_type=hint_type.value,
            context_sentence=context_sentence,
        )

        safe_hint, was_intercepted = sanitize_hint_prompt_with_audit(
            hint_prompt=raw_hint,
            original_span=unit.original_span,
            target_correction=unit.target_correction,
            error_category=unit.error_category,
        )
        if was_intercepted:
            self.hint_leak_intercepted_total += 1
            hint_type = AllowedHintType.METALINGUISTIC_CLUE

        now_utc = self._clock.now_utc()
        updated = await self._repository.atomic_update_feedback_state(
            user_id=user_id,
            unit_id=error_node_id,
            expected_state=FeedbackState.DETECTED,
            expected_attempt_count=0,
            updates={
                "feedback_state": FeedbackState.PROMPTED_ATTEMPT_1,
                "attempt_count": 1,
                "noticed": True,
                "last_hint_type": hint_type,
                "last_hint_prompt": safe_hint,
                "updated_at": now_utc,
            },
        )
        if updated is None:
            raise InvalidStateTransitionError(
                "Concurrent state update prevented Stage 1 prompt dispatch.",
                details={"error_node_id": str(error_node_id)},
            )

        response = Stage1PromptResponse(
            error_node_id=updated.unit_id,
            original_span=updated.original_span,
            error_category=unit.error_category.value,
            hint_type=hint_type,
            hint_prompt=safe_hint,
        )
        assert_no_target_leak_in_payload(updated.attempt_count, response.model_dump())
        return response

    async def submit_attempt(
        self,
        user_id: UUID,
        error_node_id: UUID,
        request: SubmitAttemptRequest,
        *,
        user_timezone: str = "America/Sao_Paulo",
    ) -> FeedbackTurnResponse:
        """Process a learner's Stage 1 self-repair or Stage 2 original reformulation attempt."""
        unit = await self._require_error_node(user_id, error_node_id)
        assert unit.error_category is not None
        current_state = unit.feedback_state or FeedbackState.DETECTED

        normalized_submission = normalize_text(request.submission)
        if not normalized_submission:
            raise UnchangedOrEmptyAttemptError("Submission cannot be empty or punctuation-only.")

        now_utc = self._clock.now_utc()

        if current_state == FeedbackState.PROMPTED_ATTEMPT_1:
            if unit.attempt_count != 1:
                raise InvalidStateTransitionError(
                    "prompted_attempt_1 requires attempt_count == 1.",
                    details={"attempt_count": unit.attempt_count},
                )
            if normalized_submission == normalize_text(unit.original_span):
                raise UnchangedOrEmptyAttemptError(
                    "Submission is identical to original_span; modify the highlighted error."
                )

            submission_tokens = tokenize_normalized(request.submission)
            if len(submission_tokens) < MIN_STAGE1_TOKEN_COUNT:
                raise UnchangedOrEmptyAttemptError(
                    "Submission must contain at least 2 words to evaluate a repair attempt."
                )

            verification = await self._gemini_client.verify_feedback_attempt(
                original_span=unit.original_span,
                target_correction=unit.target_correction,
                error_category=unit.error_category.value,
                user_attempt=request.submission,
                stage="stage_1_prompt",
            )

            if verification.target_structure_fixed and verification.meaning_coherent:
                transition_state(
                    FeedbackState.PROMPTED_ATTEMPT_1, FeedbackState.REFORMULATION_VERIFIED
                )
                signals = PerformanceSignals(
                    task_measure_type=TaskMeasureType.CR,
                    modality=request.modality,
                    produced_correctly_first_try=False,
                    attempt_count=1,
                    recast_shown=False,
                    self_repaired_on_prompt=True,
                    hint_used=True,
                    used_in_novel_context=False,
                    response_latency_ms=request.response_latency_ms,
                    hesitation_ratio=request.hesitation_ratio,
                    edit_backtrack_count=request.edit_backtrack_count,
                )
                fsrs_result = await self._fsrs_service.record_review(
                    user_id=user_id,
                    unit_id=error_node_id,
                    card_state=unit.fsrs,
                    signals=signals,
                    user_timezone=user_timezone,
                    rating_override=Rating.Hard,
                    salience_level=unit.salience_level.value,
                    unit_state=unit.to_memory_unit_state(),
                )
                updated = await self._repository.atomic_update_feedback_state(
                    user_id=user_id,
                    unit_id=error_node_id,
                    expected_state=FeedbackState.PROMPTED_ATTEMPT_1,
                    expected_attempt_count=1,
                    updates={
                        "feedback_state": FeedbackState.REFORMULATION_VERIFIED,
                        "self_repaired": True,
                        "recast_shown": False,
                        "fsrs": fsrs_result.card_state,
                        "user_anchor_sentence": unit.user_anchor_sentence
                        or request.submission.strip(),
                        "updated_at": now_utc,
                    },
                )
                if updated is None:
                    raise InvalidStateTransitionError(
                        "Concurrent state update during Stage 1 verification."
                    )
                return ReformulationVerifiedResponse(
                    error_node_id=updated.unit_id,
                    attempt_count=1,
                    self_repaired=True,
                    fsrs_rating_applied=2,
                )

            # Stage 1 failed -> transition to Stage 2 Recast (attempt_count = 2)
            transition_state(FeedbackState.PROMPTED_ATTEMPT_1, FeedbackState.RECAST_SHOWN)
            explanation = _safe_contrastive_explanation(unit)
            updated = await self._repository.atomic_update_feedback_state(
                user_id=user_id,
                unit_id=error_node_id,
                expected_state=FeedbackState.PROMPTED_ATTEMPT_1,
                expected_attempt_count=1,
                updates={
                    "feedback_state": FeedbackState.RECAST_SHOWN,
                    "attempt_count": 2,
                    "recast_shown": True,
                    "contrastive_explanation": explanation,
                    "updated_at": now_utc,
                },
            )
            if updated is None:
                raise InvalidStateTransitionError(
                    "Concurrent state update during transition to recast_shown."
                )
            return Stage2RecastResponse(
                error_node_id=updated.unit_id,
                attempt_count=2,
                original_span=updated.original_span,
                error_category=unit.error_category.value,
                target_correction=updated.target_correction,
                contrastive_explanation=explanation,
                requires_original_sentence=True,
            )

        if current_state == FeedbackState.RECAST_SHOWN:
            if unit.attempt_count < 2:
                raise InvalidStateTransitionError(
                    "recast_shown requires attempt_count >= 2.",
                    details={"attempt_count": unit.attempt_count},
                )

            tokens = tokenize_normalized(request.submission)
            novelty = compute_lexical_novelty_ratio(request.submission, unit.target_correction)
            jaccard = compute_jaccard_token_overlap(request.submission, unit.target_correction)
            passes_anti_copy = (
                len(tokens) >= MIN_STAGE2_TOKEN_COUNT
                and novelty >= MIN_STAGE2_NOVELTY_RATIO
                and jaccard < MAX_STAGE2_JACCARD_OVERLAP
            )

            explanation = _safe_contrastive_explanation(unit)
            if not passes_anti_copy:
                next_attempt = unit.attempt_count + 1
                updated = await self._repository.atomic_update_feedback_state(
                    user_id=user_id,
                    unit_id=error_node_id,
                    expected_state=FeedbackState.RECAST_SHOWN,
                    expected_attempt_count=unit.attempt_count,
                    updates={
                        "attempt_count": next_attempt,
                        "updated_at": now_utc,
                    },
                )
                if updated is None:
                    raise InvalidStateTransitionError(
                        "Concurrent state update during Stage 2 anti-copy rejection."
                    )
                return Stage2RecastResponse(
                    error_node_id=updated.unit_id,
                    attempt_count=next_attempt,
                    original_span=updated.original_span,
                    error_category=unit.error_category.value,
                    target_correction=updated.target_correction,
                    contrastive_explanation=explanation,
                    requires_original_sentence=True,
                )

            verification = await self._gemini_client.verify_feedback_attempt(
                original_span=unit.original_span,
                target_correction=unit.target_correction,
                error_category=unit.error_category.value,
                user_attempt=request.submission,
                stage="stage_2_recast",
            )
            if not (verification.target_structure_fixed and verification.meaning_coherent):
                next_attempt = unit.attempt_count + 1
                updated = await self._repository.atomic_update_feedback_state(
                    user_id=user_id,
                    unit_id=error_node_id,
                    expected_state=FeedbackState.RECAST_SHOWN,
                    expected_attempt_count=unit.attempt_count,
                    updates={
                        "attempt_count": next_attempt,
                        "updated_at": now_utc,
                    },
                )
                if updated is None:
                    raise InvalidStateTransitionError(
                        "Concurrent state update during Stage 2 structural rejection."
                    )
                return Stage2RecastResponse(
                    error_node_id=updated.unit_id,
                    attempt_count=next_attempt,
                    original_span=updated.original_span,
                    error_category=unit.error_category.value,
                    target_correction=updated.target_correction,
                    contrastive_explanation=explanation,
                    requires_original_sentence=True,
                )

            transition_state(FeedbackState.RECAST_SHOWN, FeedbackState.REFORMULATION_VERIFIED)
            signals = PerformanceSignals(
                task_measure_type=TaskMeasureType.CR,
                modality=request.modality,
                produced_correctly_first_try=False,
                attempt_count=unit.attempt_count,
                recast_shown=True,
                self_repaired_on_prompt=False,
                hint_used=True,
                used_in_novel_context=True,
                response_latency_ms=request.response_latency_ms,
                hesitation_ratio=request.hesitation_ratio,
                edit_backtrack_count=request.edit_backtrack_count,
            )
            fsrs_result = await self._fsrs_service.record_review(
                user_id=user_id,
                unit_id=error_node_id,
                card_state=unit.fsrs,
                signals=signals,
                user_timezone=user_timezone,
                rating_override=Rating.Again,
                salience_level=unit.salience_level.value,
                unit_state=unit.to_memory_unit_state(),
            )
            updated = await self._repository.atomic_update_feedback_state(
                user_id=user_id,
                unit_id=error_node_id,
                expected_state=FeedbackState.RECAST_SHOWN,
                expected_attempt_count=unit.attempt_count,
                updates={
                    "feedback_state": FeedbackState.REFORMULATION_VERIFIED,
                    "self_repaired": False,
                    "recast_shown": True,
                    "fsrs": fsrs_result.card_state,
                    "user_anchor_sentence": unit.user_anchor_sentence or request.submission.strip(),
                    "updated_at": now_utc,
                },
            )
            if updated is None:
                raise InvalidStateTransitionError(
                    "Concurrent state update during Stage 2 verification."
                )
            return ReformulationVerifiedResponse(
                error_node_id=updated.unit_id,
                attempt_count=updated.attempt_count,
                self_repaired=False,
                fsrs_rating_applied=1,
            )

        raise InvalidStateTransitionError(
            f"Cannot submit feedback attempt while ErrorNode is in state '{current_state.value}'.",
            details={"feedback_state": current_state.value},
        )

    async def promote_if_procedural(
        self,
        user_id: UUID,
        error_node_id: UUID,
        *,
        delta_t_days: float = 1.0,
    ) -> LearningUnitDocument:
        """Promote reformulation_verified -> resolved once procedural gate is satisfied."""
        unit = await self._require_error_node(user_id, error_node_id)
        current_state = unit.feedback_state or FeedbackState.DETECTED
        if current_state != FeedbackState.REFORMULATION_VERIFIED or delta_t_days < 1.0:
            return unit

        evaluated_stage = evaluate_memory_stage(unit.to_memory_unit_state())
        if evaluated_stage != MemoryStage.PROCEDURAL:
            return unit

        transition_state(FeedbackState.REFORMULATION_VERIFIED, FeedbackState.RESOLVED)
        promoted = unit.model_copy(
            update={
                "memory_stage": MemoryStage.PROCEDURAL,
                "feedback_state": FeedbackState.RESOLVED,
                "updated_at": self._clock.now_utc(),
            }
        )
        return await self._repository.update_learning_unit(promoted)
