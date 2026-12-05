"""Graduated-hint corrective feedback state machine with 4-layer guardrails (§1.1–§1.4).

v2 (conceptual model p12, p16, p17): hints always come first, from the most implicit to the
most explicit, over `max_hint_rounds` rounds. The corrected form (recast) is shown only when
the last round fails or when the learner explicitly asks for it (with a warning). There is
no direct `detected -> recast_shown` shortcut for any profile.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from fsrs import Rating

from core.clock import ClockPort
from core.exceptions import (
    InvalidStateTransitionError,
    ResourceNotFoundError,
    UnchangedOrEmptyAttemptError,
)
from core.gemini_client import GeminiPort, TabPromptContext
from features.explicit_choice.policy import ExplicitChoiceKind, warning_for
from features.feedback_loop.hint_guard import (
    assert_no_target_leak_in_payload,
    build_tab_feedback_note_pt,
    build_word_bank_cues,
    compute_jaccard_token_overlap,
    compute_lexical_novelty_ratio,
    filter_safe_word_bank_cues,
    leaks_target,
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
DEFAULT_MAX_HINT_ROUNDS: int = 2

# Hint ladder from most implicit to most explicit (pedagogy-engine §1.1 v2).
HINT_LADDER: tuple[AllowedHintType, ...] = (
    AllowedHintType.CLARIFICATION_REQUEST,
    AllowedHintType.ELICITATION,
    AllowedHintType.METALINGUISTIC_CLUE,
)

ALLOWED_TRANSITIONS: dict[FeedbackState, frozenset[FeedbackState]] = {
    FeedbackState.DETECTED: frozenset({FeedbackState.PROMPTED}),
    FeedbackState.PROMPTED: frozenset(
        {
            FeedbackState.PROMPTED,
            FeedbackState.REFORMULATION_VERIFIED,
            FeedbackState.RECAST_SHOWN,
        }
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


def next_hint_type(previous: AllowedHintType | None) -> AllowedHintType:
    """Return the next, more explicit hint type on the ladder (capped at the most explicit)."""
    if previous is None:
        return HINT_LADDER[0]
    index = HINT_LADDER.index(previous)
    return HINT_LADDER[min(index + 1, len(HINT_LADDER) - 1)]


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


def _filter_safe_word_bank_cues(
    cues: Sequence[str] | None,
    original_span: str,
    target_correction: str,
) -> list[str]:
    """Filter Stage 1 word-bank cues so none leak target_correction tokens."""
    return filter_safe_word_bank_cues(cues, original_span, target_correction)


def _resolve_stage2_tab_scaffolds(
    *,
    is_tab: bool,
    energy_mood_state: str,
    cefr_band: str,
    error_category: ErrorCategory,
    is_retry: bool,
) -> tuple[str | None, list[str]]:
    if not is_tab:
        return None, []
    return (
        build_tab_feedback_note_pt(
            energy_mood_state=energy_mood_state,
            cefr_band=cefr_band,
            stage="stage_2_recast",
            is_retry=is_retry,
        ),
        build_word_bank_cues(error_category, cefr_band=cefr_band),
    )


def _safe_supportive_note(
    note: str | None,
    original_span: str,
    target_correction: str,
) -> str | None:
    """Return supportive_note_pt if provided and free of target_correction leaks."""
    if note is None:
        return None
    cleaned = note.strip()
    if not cleaned:
        return None
    if leaks_target(cleaned, original_span, target_correction):
        return (
            "Sem pressa: observe a pista acima e tente ajustar a frase do seu jeito "
            "antes de avançarmos."
        )
    return cleaned


class FeedbackStateMachine:
    """Enforces hint-first corrective feedback (Hints -> Recast -> Original Reformulation)."""

    def __init__(
        self,
        repository: MemoryRAGRepositoryPort,
        gemini_client: GeminiPort,
        fsrs_service: FSRSSchedulerService,
        clock: ClockPort,
        *,
        max_hint_rounds: int = DEFAULT_MAX_HINT_ROUNDS,
    ) -> None:
        if max_hint_rounds < 1:
            raise ValueError("max_hint_rounds must be >= 1.")
        self._repository: MemoryRAGRepositoryPort = repository
        self._gemini_client: GeminiPort = gemini_client
        self._fsrs_service: FSRSSchedulerService = fsrs_service
        self._clock: ClockPort = clock
        self.max_hint_rounds: int = max_hint_rounds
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

    async def _generate_safe_hint(
        self,
        unit: LearningUnitDocument,
        hint_type: AllowedHintType,
        tab_context: TabPromptContext | None,
    ) -> tuple[str, AllowedHintType]:
        """Generate a hint through Gemini and pass it through the HintLeakGuard."""
        assert unit.error_category is not None
        context_sentence = unit.context_examples[-1] if unit.context_examples else ""
        if tab_context is not None:
            raw_hint = await self._gemini_client.generate_stage1_hint(
                original_span=unit.original_span,
                target_correction=unit.target_correction,
                error_category=unit.error_category.value,
                hint_type=hint_type.value,
                context_sentence=context_sentence,
                tab_context=tab_context,
                cefr_band=unit.cefr_band,
            )
        else:
            raw_hint = await self._gemini_client.generate_stage1_hint(
                original_span=unit.original_span,
                target_correction=unit.target_correction,
                error_category=unit.error_category.value,
                hint_type=hint_type.value,
                context_sentence=context_sentence,
                cefr_band=unit.cefr_band,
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
        return safe_hint, hint_type

    async def dispatch_stage1_prompt(
        self,
        user_id: UUID,
        error_node_id: UUID,
        *,
        modality: Literal["speaking", "writing"] = "writing",
        gentle_support: bool = False,
        supportive_note_pt: str | None = None,
        word_bank_cues: list[str] | None = None,
        tab_context: TabPromptContext | None = None,
    ) -> Stage1PromptResponse:
        """Transition detected -> prompted (hint round 1) for every profile.

        `gentle_support` (TAB low-energy days) keeps the hint first but makes it lighter:
        it starts at the most explicit allowed hint, with supportive note and word bank cues.
        """
        unit = await self._require_error_node(user_id, error_node_id)
        current_state = unit.feedback_state or FeedbackState.DETECTED
        assert unit.error_category is not None
        now_utc = self._clock.now_utc()

        transition_state(current_state, FeedbackState.PROMPTED)

        if unit.attempt_count != 0:
            raise InvalidStateTransitionError(
                "Hint round 1 can only be dispatched when attempt_count == 0.",
                details={"attempt_count": unit.attempt_count},
            )

        if gentle_support:
            hint_type = HINT_LADDER[-1]
        else:
            hint_type = select_hint_type(
                error_category=unit.error_category,
                modality=modality,
                occurrence_count=unit.occurrence_count,
            )
        safe_hint, hint_type = await self._generate_safe_hint(unit, hint_type, tab_context)

        safe_cues = _filter_safe_word_bank_cues(
            word_bank_cues,
            unit.original_span,
            unit.target_correction,
        )
        safe_note = _safe_supportive_note(
            supportive_note_pt,
            unit.original_span,
            unit.target_correction,
        )

        updated = await self._repository.atomic_update_feedback_state(
            user_id=user_id,
            unit_id=error_node_id,
            expected_state=FeedbackState.DETECTED,
            expected_attempt_count=0,
            updates={
                "feedback_state": FeedbackState.PROMPTED,
                "attempt_count": 1,
                "hint_round": 1,
                "noticed": True,
                "last_hint_type": hint_type,
                "last_hint_prompt": safe_hint,
                "updated_at": now_utc,
            },
        )
        if updated is None:
            raise InvalidStateTransitionError(
                "Concurrent state update prevented hint dispatch.",
                details={"error_node_id": str(error_node_id)},
            )

        response = Stage1PromptResponse(
            error_node_id=updated.unit_id,
            hint_round=1,
            max_hint_rounds=self.max_hint_rounds,
            original_span=updated.original_span,
            error_category=unit.error_category.value,
            hint_type=hint_type,
            hint_prompt=safe_hint,
            supportive_note_pt=safe_note,
            word_bank_cues=safe_cues,
        )
        assert_no_target_leak_in_payload(updated.attempt_count, response.model_dump())
        return response

    async def _show_recast(
        self,
        *,
        unit: LearningUnitDocument,
        user_id: UUID,
        is_tab: bool,
        energy_mood_state: str,
        cefr_band: str,
        explicit_choice_warning: str | None = None,
    ) -> Stage2RecastResponse:
        """Transition prompted -> recast_shown and release the corrected form."""
        assert unit.error_category is not None
        transition_state(FeedbackState.PROMPTED, FeedbackState.RECAST_SHOWN)
        explanation = _safe_contrastive_explanation(unit)
        updated = await self._repository.atomic_update_feedback_state(
            user_id=user_id,
            unit_id=unit.unit_id,
            expected_state=FeedbackState.PROMPTED,
            expected_attempt_count=1,
            updates={
                "feedback_state": FeedbackState.RECAST_SHOWN,
                "attempt_count": 2,
                "recast_shown": True,
                "contrastive_explanation": explanation,
                "updated_at": self._clock.now_utc(),
            },
        )
        if updated is None:
            raise InvalidStateTransitionError(
                "Concurrent state update during transition to recast_shown."
            )
        supportive_note, word_cues = _resolve_stage2_tab_scaffolds(
            is_tab=is_tab,
            energy_mood_state=energy_mood_state,
            cefr_band=cefr_band,
            error_category=unit.error_category,
            is_retry=False,
        )
        return Stage2RecastResponse(
            error_node_id=updated.unit_id,
            attempt_count=2,
            original_span=updated.original_span,
            error_category=unit.error_category.value,
            target_correction=updated.target_correction,
            contrastive_explanation=explanation,
            requires_original_sentence=True,
            supportive_note_pt=supportive_note,
            word_bank_cues=word_cues,
            explicit_choice_warning=explicit_choice_warning,
        )

    async def explicit_reveal(
        self,
        user_id: UUID,
        error_node_id: UUID,
    ) -> Stage2RecastResponse:
        """Honor the learner's explicit request to see the answer, with a warning (p12, p16).

        Valid only while the ErrorNode is in `prompted`. The request is recorded in
        explicit_choices (kind=reveal_answer). Closing the cycle still requires an original
        sentence, rated Again like any recast.
        """
        unit = await self._require_error_node(user_id, error_node_id)
        current_state = unit.feedback_state or FeedbackState.DETECTED
        if current_state != FeedbackState.PROMPTED:
            raise InvalidStateTransitionError(
                "Explicit reveal is only available while hints are being given.",
                details={"feedback_state": current_state.value},
            )
        profile = await self._repository.get_user_profile(user_id)
        is_tab = bool(profile and profile.get("cognitive_profile") == "tab_support")
        cefr_band = str((profile.get("cefr_band") if profile else None) or unit.cefr_band or "B2")
        energy_mood_state = str(
            (profile.get("preferred_energy_mood") if profile else None) or "stable"
        )
        now_utc = self._clock.now_utc()
        await self._repository.record_explicit_choice(
            user_id=user_id,
            kind=ExplicitChoiceKind.REVEAL_ANSWER.value,
            created_at=now_utc,
            context={"error_node_id": str(error_node_id), "hint_round": unit.hint_round},
        )
        return await self._show_recast(
            unit=unit,
            user_id=user_id,
            is_tab=is_tab,
            energy_mood_state=energy_mood_state,
            cefr_band=cefr_band,
            explicit_choice_warning=warning_for(ExplicitChoiceKind.REVEAL_ANSWER),
        )

    async def _next_round_hint(
        self,
        unit: LearningUnitDocument,
        tab_context: TabPromptContext | None,
    ) -> tuple[AllowedHintType, str]:
        hint_type = next_hint_type(unit.last_hint_type)
        safe_hint, hint_type = await self._generate_safe_hint(unit, hint_type, tab_context)
        return hint_type, safe_hint

    async def submit_attempt(
        self,
        user_id: UUID,
        error_node_id: UUID,
        request: SubmitAttemptRequest,
        *,
        user_timezone: str = "America/Sao_Paulo",
        ignore_latency_penalties: bool | None = None,
    ) -> FeedbackTurnResponse:
        """Process a learner's Stage 1 self-repair or Stage 2 original reformulation attempt."""
        unit = await self._require_error_node(user_id, error_node_id)
        assert unit.error_category is not None
        current_state = unit.feedback_state or FeedbackState.DETECTED

        profile = await self._repository.get_user_profile(user_id)
        is_tab = bool(profile and profile.get("cognitive_profile") == "tab_support")
        cefr_band = str((profile.get("cefr_band") if profile else None) or unit.cefr_band or "B2")
        energy_mood_state = str(
            (profile.get("preferred_energy_mood") if profile else None) or "stable"
        )
        tab_context = TabPromptContext(enabled=True, cefr_band=cefr_band) if is_tab else None
        if ignore_latency_penalties is None:
            resolved_ignore_latency = is_tab
        else:
            resolved_ignore_latency = ignore_latency_penalties

        normalized_submission = normalize_text(request.submission)
        if not normalized_submission:
            raise UnchangedOrEmptyAttemptError("Submission cannot be empty or punctuation-only.")

        now_utc = self._clock.now_utc()

        if current_state == FeedbackState.PROMPTED:
            if unit.attempt_count != 1:
                raise InvalidStateTransitionError(
                    "prompted requires attempt_count == 1.",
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
                contrastive_explanation=unit.contrastive_explanation,
                cefr_band=cefr_band,
                tab_context=tab_context,
            )

            if verification.target_structure_fixed and verification.meaning_coherent:
                transition_state(FeedbackState.PROMPTED, FeedbackState.REFORMULATION_VERIFIED)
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
                    ignore_latency_penalties=resolved_ignore_latency,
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
                    expected_state=FeedbackState.PROMPTED,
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

            current_round = max(unit.hint_round, 1)
            if current_round < self.max_hint_rounds:
                # Self-repair failed but hint rounds remain: give a more explicit hint.
                transition_state(FeedbackState.PROMPTED, FeedbackState.PROMPTED)
                hint_type, safe_hint = await self._next_round_hint(unit, tab_context)
                next_round = current_round + 1
                updated = await self._repository.atomic_update_feedback_state(
                    user_id=user_id,
                    unit_id=error_node_id,
                    expected_state=FeedbackState.PROMPTED,
                    expected_attempt_count=1,
                    updates={
                        "hint_round": next_round,
                        "last_hint_type": hint_type,
                        "last_hint_prompt": safe_hint,
                        "updated_at": now_utc,
                    },
                )
                if updated is None:
                    raise InvalidStateTransitionError(
                        "Concurrent state update during next hint round."
                    )
                retry_note = (
                    verification.feedback_note.strip()
                    or "Ainda não foi dessa vez. Veja a nova pista e tente de novo."
                )
                if leaks_target(retry_note, unit.original_span, unit.target_correction):
                    retry_note = "Ainda não foi dessa vez. Veja a nova pista e tente de novo."
                response = Stage1PromptResponse(
                    error_node_id=updated.unit_id,
                    hint_round=next_round,
                    max_hint_rounds=self.max_hint_rounds,
                    original_span=updated.original_span,
                    error_category=unit.error_category.value,
                    hint_type=hint_type,
                    hint_prompt=safe_hint,
                    feedback_note=retry_note,
                    supportive_note_pt=_safe_supportive_note(
                        build_tab_feedback_note_pt(
                            energy_mood_state=energy_mood_state,
                            cefr_band=cefr_band,
                            stage="stage_1_prompt",
                        )
                        if is_tab
                        else None,
                        unit.original_span,
                        unit.target_correction,
                    ),
                    word_bank_cues=_filter_safe_word_bank_cues(
                        build_word_bank_cues(unit.error_category, cefr_band=cefr_band)
                        if is_tab
                        else None,
                        unit.original_span,
                        unit.target_correction,
                    ),
                )
                assert_no_target_leak_in_payload(1, response.model_dump())
                return response

            # Last hint round failed -> show the corrected form (recast).
            return await self._show_recast(
                unit=unit,
                user_id=user_id,
                is_tab=is_tab,
                energy_mood_state=energy_mood_state,
                cefr_band=cefr_band,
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
            supportive_note, word_cues = _resolve_stage2_tab_scaffolds(
                is_tab=is_tab,
                energy_mood_state=energy_mood_state,
                cefr_band=cefr_band,
                error_category=unit.error_category,
                is_retry=True,
            )
            if not passes_anti_copy:
                next_attempt = unit.attempt_count + 1
                anti_copy_note = (
                    f"Sua frase precisa ter pelo menos {MIN_STAGE2_TOKEN_COUNT} palavras em "
                    f"inglês (você enviou {len(tokens)}). Clique em um início acima e "
                    "complete com sua ideia."
                    if len(tokens) < MIN_STAGE2_TOKEN_COUNT
                    else "Sua frase ficou muito parecida com o exemplo acima. Mude o assunto "
                    "ou as palavras ao redor mantendo a mesma estrutura."
                )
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
                    feedback_note=anti_copy_note,
                    supportive_note_pt=supportive_note,
                    word_bank_cues=word_cues,
                )

            verification = await self._gemini_client.verify_feedback_attempt(
                original_span=unit.original_span,
                target_correction=unit.target_correction,
                error_category=unit.error_category.value,
                user_attempt=request.submission,
                stage="stage_2_recast",
                contrastive_explanation=unit.contrastive_explanation,
                cefr_band=cefr_band,
                tab_context=tab_context,
            )
            if not (verification.target_structure_fixed and verification.meaning_coherent):
                next_attempt = unit.attempt_count + 1
                rejection_note = (
                    verification.feedback_note.strip()
                    or "Ainda não identificamos a estrutura aplicada em uma frase nova. "
                    "Compare com a Forma Natural acima e tente ajustar."
                )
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
                    feedback_note=rejection_note,
                    supportive_note_pt=supportive_note,
                    word_bank_cues=word_cues,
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
