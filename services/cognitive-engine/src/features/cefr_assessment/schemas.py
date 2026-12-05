"""Pydantic v2 contracts for CEFR placement assessment aligned with JSONSchema.md."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from features.auth.schemas import CefrBand, CognitiveProfile

CefrLevel = Literal["A1", "A2", "B1", "B2", "C1", "C2"]
CefrInputModality = Literal["text", "audio_transcript"]
CefrErrorCategory = Literal[
    "verb_tense",
    "subject_verb_agreement",
    "preposition",
    "article_determiner",
    "word_order",
    "false_friend_l1",
    "collocation_vocabulary",
    "mechanics_spelling",
]


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class CefrCriterionScore(BaseModel):
    """Single analytic CEFR dimension score with concrete evidence."""

    model_config = ConfigDict(extra="forbid")

    level: CefrLevel
    score: int = Field(ge=0, le=100)
    evidence: str


class CefrCriteriaBreakdown(BaseModel):
    """Four independent analytic dimensions evaluated prior to final CEFR gating."""

    model_config = ConfigDict(extra="forbid")

    lexical_range: CefrCriterionScore
    grammatical_accuracy: CefrCriterionScore
    syntactic_complexity: CefrCriterionScore
    coherence_and_cohesion: CefrCriterionScore


class CefrDetectedErrorItem(BaseModel):
    """Concrete, actionable learner error extracted with Brazilian Portuguese feedback."""

    model_config = ConfigDict(extra="forbid")

    original_span: str
    correction: str
    category: CefrErrorCategory
    explanation_pt: str = Field(
        description="Concise rule explanation in Portuguese for the learner."
    )


class CefrEvaluationOutput(BaseModel):
    """Structured CEFR placement assessment output matching docs/levelCEFR/JSONSchema.md."""

    model_config = ConfigDict(extra="forbid")

    cefr_level: CefrLevel = Field(
        description="Final calibrated CEFR level after applying gating rules."
    )
    numeric_score: int = Field(
        ge=0,
        le=100,
        description=(
            "Granular score: A1(0-19), A2(20-39), B1(40-59), B2(60-79), C1(80-94), C2(95-100)."
        ),
    )
    confidence_score: float = Field(
        ge=0.0,
        le=1.0,
        description="Statistical confidence based on sample length and syntactic evidence.",
    )
    word_count: int = Field(ge=0)
    criteria_breakdown: CefrCriteriaBreakdown
    gating_caps_triggered: list[str] = Field(
        description=(
            "List of negative gating rules that blocked a higher CEFR classification. "
            "Empty if none."
        )
    )
    detected_errors: list[CefrDetectedErrorItem]
    next_focus_pt: str = Field(
        description=(
            "Single highest-leverage grammar or vocabulary target to unlock the next CEFR level, "
            "in Portuguese."
        )
    )


class CefrAssessmentRequest(BaseModel):
    """Validated HTTP request payload for initial CEFR placement assessment."""

    model_config = ConfigDict(extra="forbid")

    input_modality: CefrInputModality = "text"
    task_prompt: str = Field(min_length=10, max_length=1000)
    user_response: str = Field(min_length=10, max_length=6000)

    @field_validator("task_prompt", "user_response")
    @classmethod
    def _validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 10:
            raise ValueError(
                "Field must contain at least 10 non-whitespace characters and not be blank."
            )
        return cleaned


class CefrOnboardingResponse(BaseModel):
    """HTTP response envelope returned after CEFR placement assessment and profile update."""

    model_config = ConfigDict(extra="forbid")

    assessment_id: UUID
    user_id: UUID
    input_modality: CefrInputModality
    assessed_at: datetime
    onboarding_completed: Literal[True] = True
    persisted_error_nodes_count: int = Field(ge=0)
    assessment: CefrEvaluationOutput

    @field_validator("assessed_at")
    @classmethod
    def _normalize_assessed_at(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class SkipCefrOnboardingRequest(BaseModel):
    """Validated payload allowing a learner to skip initial CEFR assessment with defaults."""

    model_config = ConfigDict(extra="forbid")

    # v2 (p7, p25): "Começo do zero" maps to pre_A1.
    cefr_band: CefrBand = "B1"
    cognitive_profile: CognitiveProfile = "standard"


__all__ = [
    "CefrAssessmentRequest",
    "CefrCriteriaBreakdown",
    "CefrCriterionScore",
    "CefrDetectedErrorItem",
    "CefrErrorCategory",
    "CefrEvaluationOutput",
    "CefrInputModality",
    "CefrLevel",
    "CefrOnboardingResponse",
    "SkipCefrOnboardingRequest",
]
