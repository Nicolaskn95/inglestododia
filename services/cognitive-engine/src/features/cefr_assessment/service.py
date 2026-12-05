"""CEFR placement assessment service with anti-inflation calibration and ErrorNode seeding."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Literal, Protocol, cast
from uuid import UUID, uuid4

from core.cefr import PRE_A1_MAX_PLACEMENT_SCORE
from core.clock import ClockPort
from core.embeddings import EmbeddingPort
from core.exceptions import ResourceNotFoundError
from core.gemini_client import TabPromptContext
from features.auth.schemas import CefrBand, CognitiveProfile, UserDocument, UserSessionDTO
from features.cefr_assessment.schemas import (
    CefrAssessmentRequest,
    CefrDetectedErrorItem,
    CefrEvaluationOutput,
    CefrInputModality,
    CefrLevel,
    CefrOnboardingResponse,
)
from features.feedback_loop.hint_guard import normalize_text
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage
from features.fsrs_scheduler.service import FSRSSchedulerService
from features.memory_rag.schemas import LearningUnitDocument, SalienceLevel, UnitType

CEFR_ERROR_DEDUP_MIN_COSINE: float = 0.92
MAX_CONTEXT_EXAMPLES_FIFO: int = 5
MAX_ATOMIC_EMBEDDING_WORDS: int = 120

_WORD_RE = re.compile(r"[a-zA-Z0-9']+")

CEFR_LEVEL_ORDER: dict[str, int] = {
    "pre_A1": 0,
    "A1": 1,
    "A2": 2,
    "B1": 3,
    "B2": 4,
    "C1": 5,
    "C2": 6,
}

CEFR_TO_ERROR_CATEGORY: dict[str, ErrorCategory] = {
    "verb_tense": ErrorCategory.VERB_TENSE,
    "subject_verb_agreement": ErrorCategory.SUBJECT_VERB_AGREEMENT,
    "preposition": ErrorCategory.PREPOSITION,
    "article_determiner": ErrorCategory.ARTICLE_DETERMINER,
    "word_order": ErrorCategory.SYNTAX_ORDER,
    "false_friend_l1": ErrorCategory.LEXICAL_COLLOCATION,
    "collocation_vocabulary": ErrorCategory.LEXICAL_COLLOCATION,
    "mechanics_spelling": ErrorCategory.MORPHOLOGICAL_INFLECTION,
}


class CefrGeminiPort(Protocol):
    """Minimal structural port for CEFR placement LLM evaluation."""

    async def evaluate_cefr_placement(
        self,
        *,
        input_modality: Literal["text", "audio_transcript"],
        task_prompt: str,
        user_response: str,
    ) -> CefrEvaluationOutput:
        """Evaluate learner sample into structured CEFR assessment output."""
        ...


class CefrAssessmentRepositoryPort(Protocol):
    """Structural repository port aligned with the frozen Phase 0 persistence contract."""

    async def get_user_profile(self, user_id: UUID) -> dict[str, object] | None:
        """Retrieve user profile document."""
        ...

    async def upsert_user_profile(
        self,
        user_id: UUID,
        data: dict[str, object],
    ) -> None:
        """Upsert user profile document."""
        ...

    async def save_cefr_assessment(
        self,
        assessment_doc: dict[str, object],
    ) -> None:
        """Persist a CEFR assessment record in cefr_assessments."""
        ...

    async def get_latest_cefr_assessment(
        self,
        user_id: UUID,
    ) -> dict[str, object] | None:
        """Retrieve the most recent CEFR assessment record for user_id."""
        ...

    async def find_similar_learning_unit(
        self,
        *,
        user_id: UUID,
        unit_type: UnitType,
        query_embedding: list[float],
        min_cosine: float,
        error_category: ErrorCategory | None = None,
    ) -> tuple[LearningUnitDocument, float] | None:
        """Find highest-similarity duplicate unit above min_cosine."""
        ...

    async def upsert_learning_unit(
        self,
        unit: LearningUnitDocument | Mapping[str, object],
    ) -> LearningUnitDocument:
        """Insert or replace an atomic LearningUnitDocument."""
        ...

    async def update_learning_unit(
        self,
        unit: LearningUnitDocument,
    ) -> LearningUnitDocument:
        """Persist updated state for an existing LearningUnitDocument."""
        ...


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _count_words(text: str) -> int:
    return len(_WORD_RE.findall(text))


def _truncate_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words])


def _coerce_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, (float, str)):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _calibrate_assessment(
    raw: CefrEvaluationOutput,
    actual_word_count: int,
) -> CefrEvaluationOutput:
    """Apply deterministic anti-inflation length and confidence calibration."""
    cefr_level: CefrLevel = raw.cefr_level
    numeric_score: int = raw.numeric_score
    confidence_score: float = raw.confidence_score
    gating_caps = list(raw.gating_caps_triggered)

    if actual_word_count < 20:
        has_length_cap = any("< 20" in note or "20 words" in note.lower() for note in gating_caps)
        if CEFR_LEVEL_ORDER[cefr_level] > CEFR_LEVEL_ORDER["B1"]:
            cefr_level = "B1"
            numeric_score = min(numeric_score, 59)
            if not has_length_cap:
                gating_caps.append(
                    "Sample length < 20 words: CEFR level capped at B1 maximum "
                    "(insufficient evidence for higher levels)."
                )
        elif cefr_level == "B1" and numeric_score > 59:
            numeric_score = 59

        if confidence_score > 0.40:
            confidence_score = 0.40
            if not has_length_cap and not any("confidence" in note.lower() for note in gating_caps):
                gating_caps.append("Sample length < 20 words: confidence_score capped at 0.40.")
    elif actual_word_count <= 49:
        confidence_score = round(max(0.45, min(0.70, confidence_score)), 4)
    else:
        confidence_score = round(max(0.75, min(0.95, confidence_score)), 4)

    return raw.model_copy(
        update={
            "cefr_level": cefr_level,
            "numeric_score": numeric_score,
            "confidence_score": confidence_score,
            "word_count": actual_word_count,
            "gating_caps_triggered": gating_caps,
        }
    )


class CefrAssessmentService:
    """Orchestrates initial CEFR placement evaluation, ErrorNode seeding, and profile sync."""

    def __init__(
        self,
        *,
        repository: CefrAssessmentRepositoryPort,
        embedding_provider: EmbeddingPort,
        gemini_client: CefrGeminiPort,
        clock: ClockPort,
    ) -> None:
        self._repository: CefrAssessmentRepositoryPort = repository
        self._embedding_provider: EmbeddingPort = embedding_provider
        self._gemini_client: CefrGeminiPort = gemini_client
        self._clock: ClockPort = clock

    async def assess_and_persist(
        self,
        *,
        user_id: UUID,
        request: CefrAssessmentRequest,
        tab_context: TabPromptContext | None = None,
    ) -> CefrOnboardingResponse:
        """Run calibrated CEFR evaluation, seed ErrorNodes, and mark onboarding complete."""
        now_utc = _ensure_utc(self._clock.now_utc())
        actual_word_count = _count_words(request.user_response)
        existing_profile = await self._repository.get_user_profile(user_id)
        resolved_tab_context = tab_context
        if (
            resolved_tab_context is None
            and existing_profile is not None
            and existing_profile.get("cognitive_profile") == "tab_support"
        ):
            resolved_tab_context = TabPromptContext(enabled=True)

        if resolved_tab_context is not None:
            raw_evaluation = await self._gemini_client.evaluate_cefr_placement(  # type: ignore[call-arg]
                input_modality=request.input_modality,
                task_prompt=request.task_prompt,
                user_response=request.user_response,
                tab_context=resolved_tab_context,
            )
        else:
            raw_evaluation = await self._gemini_client.evaluate_cefr_placement(
                input_modality=request.input_modality,
                task_prompt=request.task_prompt,
                user_response=request.user_response,
            )
        calibrated = _calibrate_assessment(raw_evaluation, actual_word_count)

        persisted_error_nodes_count = await self._seed_error_nodes(
            user_id=user_id,
            cefr_level=calibrated.cefr_level,
            detected_errors=calibrated.detected_errors,
            now_utc=now_utc,
        )

        assessment_id = uuid4()
        assessment_doc: dict[str, object] = {
            "assessment_id": str(assessment_id),
            "user_id": str(user_id),
            "input_modality": request.input_modality,
            "task_prompt": request.task_prompt,
            "user_response": request.user_response,
            "assessed_at": now_utc,
            "onboarding_completed": True,
            "persisted_error_nodes_count": persisted_error_nodes_count,
            "assessment": calibrated.model_dump(mode="python"),
        }
        await self._repository.save_cefr_assessment(assessment_doc)

        updated_profile: dict[str, object] = (
            dict(existing_profile)
            if existing_profile is not None
            else {
                "user_id": str(user_id),
                "created_at": now_utc,
            }
        )
        updated_profile["user_id"] = str(user_id)
        # v2 (p7, p25): a very low A1 placement starts the learner at pre_A1.
        updated_profile["cefr_band"] = (
            "pre_A1"
            if calibrated.cefr_level == "A1"
            and calibrated.numeric_score <= PRE_A1_MAX_PLACEMENT_SCORE
            else calibrated.cefr_level
        )
        updated_profile["onboarding_completed"] = True
        updated_profile["updated_at"] = now_utc
        updated_profile["cefr_profile"] = {
            "cefr_level": updated_profile["cefr_band"],
            "numeric_score": calibrated.numeric_score,
            "confidence_score": calibrated.confidence_score,
            "criteria_breakdown": calibrated.criteria_breakdown.model_dump(mode="python"),
            "next_focus_pt": calibrated.next_focus_pt,
            "gating_caps_triggered": list(calibrated.gating_caps_triggered),
            "assessed_at": now_utc,
        }
        await self._repository.upsert_user_profile(user_id, updated_profile)

        return CefrOnboardingResponse(
            assessment_id=assessment_id,
            user_id=user_id,
            input_modality=request.input_modality,
            assessed_at=now_utc,
            onboarding_completed=True,
            persisted_error_nodes_count=persisted_error_nodes_count,
            assessment=calibrated,
        )

    async def _seed_error_nodes(
        self,
        *,
        user_id: UUID,
        cefr_level: CefrLevel,
        detected_errors: list[CefrDetectedErrorItem],
        now_utc: datetime,
    ) -> int:
        prepared: list[tuple[str, str, str, ErrorCategory, str, str]] = []
        for err in detected_errors:
            orig = err.original_span.strip()
            corr = err.correction.strip()
            if not orig or not corr:
                continue
            if normalize_text(orig) == normalize_text(corr):
                continue

            safe_orig = _truncate_words(orig, MAX_ATOMIC_EMBEDDING_WORDS)
            mapped_category = CEFR_TO_ERROR_CATEGORY[err.category]
            emb_text = _truncate_words(
                f"[{mapped_category.value}] gap: {safe_orig} "
                f"| target: {err.category} | anchor: {corr}",
                MAX_ATOMIC_EMBEDDING_WORDS,
            )
            explanation_pt = (
                err.explanation_pt.strip()
                or f"Ajuste a estrutura de {err.category.replace('_', ' ')}: '{corr}'."
            )[:220]
            prepared.append(
                (safe_orig, corr, err.category, mapped_category, emb_text, explanation_pt)
            )

        if not prepared:
            return 0

        embeddings = await self._embedding_provider.embed_texts([item[4] for item in prepared])
        initial_d0 = FSRSSchedulerService.compute_initial_difficulty(
            salience_level=SalienceLevel.SALIENT.value
        )

        persisted_count = 0
        for (safe_orig, corr, raw_cat, mapped_cat, emb_text, expl_pt), embedding in zip(
            prepared, embeddings, strict=True
        ):
            duplicate = await self._repository.find_similar_learning_unit(
                user_id=user_id,
                unit_type=UnitType.ERROR_NODE,
                query_embedding=embedding,
                min_cosine=CEFR_ERROR_DEDUP_MIN_COSINE,
                error_category=mapped_cat,
            )
            if duplicate is not None:
                existing_unit, _sim = duplicate
                examples = [*existing_unit.context_examples, safe_orig][-MAX_CONTEXT_EXAMPLES_FIFO:]
                merged_stage = (
                    MemoryStage.DECLARATIVE
                    if existing_unit.memory_stage == MemoryStage.PROCEDURAL
                    else existing_unit.memory_stage
                )
                merged = existing_unit.model_copy(
                    update={
                        "occurrence_count": existing_unit.occurrence_count + 1,
                        "context_examples": examples,
                        "feedback_state": FeedbackState.DETECTED,
                        "attempt_count": 0,
                        "hint_round": 0,
                        "recast_shown": False,
                        "memory_stage": merged_stage,
                        "fsrs": existing_unit.fsrs.model_copy(update={"target_reached": False}),
                        "updated_at": now_utc,
                    }
                )
                await self._repository.update_learning_unit(merged)
                persisted_count += 1
                continue

            new_unit = LearningUnitDocument(
                user_id=user_id,
                unit_type=UnitType.ERROR_NODE,
                cefr_band=cefr_level,
                origin_mode="cefr_onboarding",
                canonical_text=safe_orig,
                original_span=safe_orig,
                target_correction=corr,
                abstract_rule=raw_cat,
                contrastive_explanation=expl_pt,
                error_category=mapped_cat,
                salience_level=SalienceLevel.SALIENT,
                noticed=True,
                feedback_state=FeedbackState.DETECTED,
                attempt_count=0,
                occurrence_count=1,
                context_examples=[safe_orig],
                memory_stage=MemoryStage.DECLARATIVE,
                fsrs=FSRSCardState(
                    due_at=now_utc,
                    stability=0.0,
                    difficulty=initial_d0,
                    fsrs_state=0,
                ),
                embedding_text=emb_text,
                embedding=embedding,
                created_at=now_utc,
                updated_at=now_utc,
            )
            await self._repository.upsert_learning_unit(new_unit)
            persisted_count += 1

        return persisted_count

    async def get_latest_assessment(
        self,
        *,
        user_id: UUID,
    ) -> CefrOnboardingResponse:
        """Retrieve the latest CEFR placement assessment for user_id or raise 404."""
        raw = await self._repository.get_latest_cefr_assessment(user_id)
        if raw is None:
            raise ResourceNotFoundError(
                f"No CEFR placement assessment found for user '{user_id}'.",
                details={"user_id": str(user_id)},
            )
        return CefrOnboardingResponse(
            assessment_id=UUID(str(raw["assessment_id"])),
            user_id=UUID(str(raw["user_id"])),
            input_modality=cast(CefrInputModality, raw["input_modality"]),
            assessed_at=cast(datetime, raw["assessed_at"]),
            onboarding_completed=True,
            persisted_error_nodes_count=_coerce_int(raw.get("persisted_error_nodes_count", 0)),
            assessment=CefrEvaluationOutput.model_validate(raw["assessment"]),
        )

    async def skip_onboarding(
        self,
        *,
        user_id: UUID,
        cefr_band: CefrBand = "B1",
        cognitive_profile: CognitiveProfile = "standard",
    ) -> UserSessionDTO:
        """Mark onboarding completed without a written diagnostic using chosen starting defaults."""
        now_utc = _ensure_utc(self._clock.now_utc())
        existing_profile = await self._repository.get_user_profile(user_id)
        if existing_profile is None:
            raise ResourceNotFoundError(
                f"User profile '{user_id}' was not found.",
                details={"user_id": str(user_id)},
            )

        user_doc = UserDocument.model_validate(existing_profile)
        updated_user = user_doc.model_copy(
            update={
                "onboarding_completed": True,
                "cefr_band": cefr_band,
                "cognitive_profile": cognitive_profile,
                "updated_at": now_utc,
            }
        )
        await self._repository.upsert_user_profile(
            user_id,
            updated_user.model_dump(mode="python"),
        )
        return updated_user.to_session_dto()


__all__ = [
    "CEFR_ERROR_DEDUP_MIN_COSINE",
    "CEFR_LEVEL_ORDER",
    "CEFR_TO_ERROR_CATEGORY",
    "CefrAssessmentRepositoryPort",
    "CefrAssessmentService",
    "CefrGeminiPort",
]
