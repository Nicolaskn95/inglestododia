"""Discriminated Pydantic v2 contracts for the graduated-hint corrective feedback FSM (§1.3)."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class FeedbackState(StrEnum):
    """Canonical lifecycle states of an ErrorNode."""

    DETECTED = "detected"
    PROMPTED = "prompted"
    RECAST_SHOWN = "recast_shown"
    REFORMULATION_VERIFIED = "reformulation_verified"
    RESOLVED = "resolved"


LEGACY_FEEDBACK_STATE_ALIASES: dict[str, str] = {"prompted_attempt_1": "prompted"}


class AllowedHintType(StrEnum):
    """Pedagogically valid Stage 1 prompt moves (recast and direct translation forbidden)."""

    METALINGUISTIC_CLUE = "metalinguistic_clue"
    CLARIFICATION_REQUEST = "clarification_request"
    ELICITATION = "elicitation"


class ErrorCategory(StrEnum):
    """Closed taxonomy of 9 grammatical, lexical, and intelligibility error categories."""

    VERB_TENSE = "verb_tense"
    PREPOSITION = "preposition"
    LEXICAL_COLLOCATION = "lexical_collocation"
    SYNTAX_ORDER = "syntax_order"
    SUBJECT_VERB_AGREEMENT = "subject_verb_agreement"
    ARTICLE_DETERMINER = "article_determiner"
    CONDITIONAL_MODALITY = "conditional_modality"
    MORPHOLOGICAL_INFLECTION = "morphological_inflection"
    PRONUNCIATION_INTELLIGIBILITY = "pronunciation_intelligibility"


class Stage1PromptResponse(BaseModel):
    """Only DTO permitted while state == prompted (any hint round).

    target_correction and contrastive_explanation are structurally absent from this schema.
    """

    model_config = ConfigDict(extra="forbid")

    stage: Literal["stage_1_prompt"] = "stage_1_prompt"
    error_node_id: UUID
    feedback_state: Literal[FeedbackState.PROMPTED] = FeedbackState.PROMPTED
    attempt_count: Literal[1] = 1
    hint_round: int = Field(default=1, ge=1)
    max_hint_rounds: int = Field(default=2, ge=1)
    original_span: str
    error_category: str
    hint_type: AllowedHintType
    hint_prompt: str
    feedback_note: str | None = None
    supportive_note_pt: str | None = None
    word_bank_cues: list[str] = Field(default_factory=list)


class Stage2RecastResponse(BaseModel):
    """DTO permitted exclusively when attempt_count >= 2 and state == recast_shown."""

    model_config = ConfigDict(extra="forbid")

    stage: Literal["stage_2_recast"] = "stage_2_recast"
    error_node_id: UUID
    feedback_state: Literal[FeedbackState.RECAST_SHOWN] = FeedbackState.RECAST_SHOWN
    attempt_count: int = Field(ge=2)
    original_span: str
    error_category: str
    target_correction: str
    contrastive_explanation: str = Field(max_length=220)
    requires_original_sentence: Literal[True] = True
    feedback_note: str | None = None
    supportive_note_pt: str | None = None
    word_bank_cues: list[str] = Field(default_factory=list)
    explicit_choice_warning: str | None = None


class ReformulationVerifiedResponse(BaseModel):
    """DTO emitted once a Stage 1 self-repair or Stage 2 original sentence is verified."""

    model_config = ConfigDict(extra="forbid")

    stage: Literal["verified"] = "verified"
    error_node_id: UUID
    feedback_state: Literal[FeedbackState.REFORMULATION_VERIFIED] = (
        FeedbackState.REFORMULATION_VERIFIED
    )
    attempt_count: int = Field(ge=1)
    self_repaired: bool
    fsrs_rating_applied: Literal[1, 2]


FeedbackTurnResponse = Annotated[
    Stage1PromptResponse | Stage2RecastResponse | ReformulationVerifiedResponse,
    Field(discriminator="stage"),
]


class SubmitAttemptRequest(BaseModel):
    """Client payload to submit a corrective feedback attempt.

    extra='forbid' blocks client-forged attempt_count or reveal flags.
    """

    model_config = ConfigDict(extra="forbid")

    submission: str
    modality: Literal["speaking", "writing"] = "writing"
    response_latency_ms: int = Field(default=1500, ge=0)
    hesitation_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    edit_backtrack_count: int = Field(default=0, ge=0)


class ExplicitRevealRequest(BaseModel):
    """Learner's explicit request to see the corrected form before the last hint round (p12)."""

    model_config = ConfigDict(extra="forbid")

    acknowledged_warning: Literal[True]
