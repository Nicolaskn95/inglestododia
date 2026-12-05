"""Pydantic v2 contracts for atomic learning units, Noticing spans, RAG bundles, and ingestion."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from features.feedback_loop.schemas import (
    LEGACY_FEEDBACK_STATE_ALIASES,
    AllowedHintType,
    ErrorCategory,
    FeedbackState,
)
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage, MemoryUnitState


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class UnitType(StrEnum):
    """Allowed atomic unit types stored in learning_units (raw transcripts forbidden)."""

    ERROR_NODE = "error_node"
    ACTIVE_CHUNK = "active_chunk"


class SalienceLevel(StrEnum):
    """Perceptual salience classification governing visual highlight and D0 penalty."""

    BOUND = "bound"
    CONTRACTED = "contracted"
    HOMOPHONOUS = "homophonous"
    SALIENT = "salient"


class HighlightStyle(StrEnum):
    """Deterministic visual highlight style for Noticing spans."""

    UNDERLINE_DOTTED_BOLD = "underline_dotted_bold"
    PILL_OUTLINE_STRUCTURAL = "pill_outline_structural"
    HIGHLIGHT_AMBER_GAP = "highlight_amber_gap"


class NoticingSpan(BaseModel):
    """Single structural Noticing annotation (direct L1 translation strictly forbidden)."""

    model_config = ConfigDict(extra="forbid")

    span_id: UUID = Field(default_factory=uuid4)
    unit_id: UUID | None = None
    start_char: int = Field(ge=0)
    end_char: int = Field(gt=0)
    surface_text: str = Field(min_length=1)
    salience_level: SalienceLevel
    highlight_style: HighlightStyle
    structural_tag: str = Field(max_length=64)
    contrastive_l2_pair: str | None = Field(default=None, max_length=120)
    requires_noticing_check: bool = True

    @model_validator(mode="after")
    def _validate_char_bounds(self) -> NoticingSpan:
        if self.end_char <= self.start_char:
            raise ValueError("end_char must be strictly greater than start_char.")
        return self


class NoticingAnnotationBatch(BaseModel):
    """Bounded batch of Noticing annotations obeying <= 15% tokens and zero direct L1 gloss."""

    model_config = ConfigDict(extra="forbid")

    allow_direct_translation: Literal[False] = False
    max_highlighted_token_pct: Literal[15] = 15
    spans: list[NoticingSpan] = Field(default_factory=list, max_length=5)


class NoticingSpanRecord(BaseModel):
    """Server-side tracking record for the 120-second Noticing confirmation window."""

    model_config = ConfigDict(extra="forbid")

    span_id: UUID
    user_id: UUID
    unit_id: UUID | None = None
    session_id: UUID | None = None
    surface_text: str
    structural_tag: str
    presented_at: datetime
    activated: bool = True
    confirmed_at: datetime | None = None
    confirmed: bool = False

    @field_validator("presented_at")
    @classmethod
    def _normalize_presented(cls, value: datetime) -> datetime:
        normalized = _ensure_utc(value)
        assert normalized is not None
        return normalized

    @field_validator("confirmed_at")
    @classmethod
    def _normalize_confirmed(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc(value)


class NoticingConfirmRequest(BaseModel):
    """Learner response confirming active Noticing within 120 seconds."""

    model_config = ConfigDict(extra="forbid")

    user_response: str = Field(min_length=1, max_length=300)


class NoticingConfirmResponse(BaseModel):
    """Confirmation result enabling FSRS eligibility for the noticed structure."""

    model_config = ConfigDict(extra="forbid")

    span_id: UUID
    unit_id: UUID | None = None
    noticed: Literal[True] = True
    confirmed_at: datetime
    fsrs_eligible: bool


class NoticingActivateResponse(BaseModel):
    """Remaining 120s confirmation windows synced when entering Block 2 Noticing."""

    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    remaining_seconds_by_span: dict[str, int]


class LearningUnitDocument(BaseModel):
    """Unified atomic document persisted in MongoDB collection learning_units."""

    model_config = ConfigDict(extra="forbid")

    unit_id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    unit_type: UnitType
    cefr_band: str = "B2"
    origin_mode: str = "daily_learning"
    canonical_text: str
    original_span: str = ""
    target_correction: str = ""
    abstract_rule: str = ""
    contrastive_explanation: str = ""
    syntactic_frame: str = ""
    user_anchor_sentence: str = ""
    error_category: ErrorCategory | None = None
    salience_level: SalienceLevel = SalienceLevel.SALIENT
    noticed: bool = True
    feedback_state: FeedbackState | None = None
    attempt_count: int = Field(default=0, ge=0)
    recast_shown: bool = False
    self_repaired: bool = False
    hint_round: int = Field(default=0, ge=0)
    last_hint_type: AllowedHintType | None = None
    last_hint_prompt: str | None = None
    occurrence_count: int = Field(default=1, ge=1)
    context_examples: list[str] = Field(default_factory=list)
    memory_stage: MemoryStage = MemoryStage.DECLARATIVE
    spontaneous_fr_successes: int = Field(default=0, ge=0)
    consecutive_clean_reviews: int = Field(default=0, ge=0)
    lapses_last_30d: int = Field(default=0, ge=0)
    fsrs: FSRSCardState
    embedding_text: str = ""
    embedding: list[float] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    last_used_at: datetime | None = None

    @field_validator("feedback_state", mode="before")
    @classmethod
    def _migrate_legacy_feedback_state(cls, value: object) -> object:
        """Map v1 state names (e.g. 'prompted_attempt_1') to their v2 equivalents."""
        if isinstance(value, str):
            return LEGACY_FEEDBACK_STATE_ALIASES.get(value, value)
        return value

    @field_validator("created_at", "updated_at")
    @classmethod
    def _normalize_required_dt(cls, value: datetime) -> datetime:
        normalized = _ensure_utc(value)
        assert normalized is not None
        return normalized

    @field_validator("last_used_at")
    @classmethod
    def _normalize_optional_dt(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc(value)

    @model_validator(mode="after")
    def _validate_unit_invariants(self) -> LearningUnitDocument:
        if self.unit_type == UnitType.ERROR_NODE:
            if self.feedback_state is None:
                self.feedback_state = FeedbackState.DETECTED
            if self.error_category is None:
                raise ValueError("ErrorNode requires a valid error_category.")
        return self

    def to_memory_unit_state(self) -> MemoryUnitState:
        """Project this document to MemoryUnitState for procedural gate evaluation."""
        return MemoryUnitState(
            unit_id=self.unit_id,
            unit_type=self.unit_type.value,
            memory_stage=self.memory_stage,
            feedback_state=self.feedback_state.value if self.feedback_state else None,
            attempt_count=self.attempt_count,
            fsrs_state=self.fsrs.fsrs_state,
            stability=self.fsrs.stability,
            lapses=self.fsrs.lapses,
            lapses_last_30d=self.lapses_last_30d,
            reps=self.fsrs.reps,
            consecutive_clean_reviews=self.consecutive_clean_reviews,
            spontaneous_fr_successes=self.spontaneous_fr_successes,
        )

    def to_mongo_doc(self) -> dict[str, object]:
        """Serialize to MongoDB document shape matching B-Tree and $vectorSearch indexes."""
        fsrs_dict: dict[str, object] = {
            "due_at": self.fsrs.due_at,
            "stability": self.fsrs.stability,
            "difficulty": self.fsrs.difficulty,
            "elapsed_days": self.fsrs.elapsed_days,
            "scheduled_days": self.fsrs.scheduled_days,
            "reps": self.fsrs.reps,
            "lapses": self.fsrs.lapses,
            "fsrs_state": self.fsrs.fsrs_state,
            "step": self.fsrs.step,
            "last_review_at": self.fsrs.last_review_at,
            "target_reached": self.fsrs.target_reached,
        }
        return {
            "_id": str(self.unit_id),
            "unit_id": str(self.unit_id),
            "user_id": str(self.user_id),
            "unit_type": self.unit_type.value,
            "cefr_band": self.cefr_band,
            "origin_mode": self.origin_mode,
            "canonical_text": self.canonical_text,
            "original_span": self.original_span,
            "target_correction": self.target_correction,
            "abstract_rule": self.abstract_rule,
            "contrastive_explanation": self.contrastive_explanation,
            "syntactic_frame": self.syntactic_frame,
            "user_anchor_sentence": self.user_anchor_sentence,
            "error_category": self.error_category.value if self.error_category else None,
            "salience_level": self.salience_level.value,
            "noticed": self.noticed,
            "feedback_state": self.feedback_state.value if self.feedback_state else None,
            "attempt_count": self.attempt_count,
            "recast_shown": self.recast_shown,
            "self_repaired": self.self_repaired,
            "last_hint_type": self.last_hint_type.value if self.last_hint_type else None,
            "last_hint_prompt": self.last_hint_prompt,
            "occurrence_count": self.occurrence_count,
            "context_examples": list(self.context_examples),
            "memory_stage": self.memory_stage.value,
            "spontaneous_fr_successes": self.spontaneous_fr_successes,
            "consecutive_clean_reviews": self.consecutive_clean_reviews,
            "lapses_last_30d": self.lapses_last_30d,
            "target_reached": self.fsrs.target_reached,
            "fsrs": fsrs_dict,
            "embedding_text": self.embedding_text,
            "embedding": list(self.embedding),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_used_at": self.last_used_at,
        }

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, object]) -> LearningUnitDocument:
        """Deserialize a MongoDB document into a strictly validated LearningUnitDocument."""
        cleaned = dict(doc)
        raw_id = cleaned.pop("_id", None)
        cleaned.pop("target_reached", None)
        cleaned.pop("topic_similarity", None)
        cleaned.pop("retrievability", None)
        cleaned.pop("hybrid_score", None)
        cleaned.pop("category_rank", None)
        cleaned.pop("category_rank_zero", None)
        cleaned.pop("pool_role", None)
        cleaned.pop("rank_score", None)
        if "unit_id" not in cleaned and raw_id is not None:
            cleaned["unit_id"] = str(raw_id)
        return cls.model_validate(cleaned)


class EpisodicSummaryDocument(BaseModel):
    """Structured daily episodic summary without literal raw transcripts.

    v2 (model p20, p28): exactly one per user per local civil day, merging every session
    of that day (UNIQUE(user_id, local_date)). `session_id` keeps the first session of the day.
    """

    model_config = ConfigDict(extra="forbid")

    summary_id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    session_id: UUID
    local_date: str = ""
    session_ids: list[UUID] = Field(default_factory=list)
    session_count: int = Field(default=1, ge=1)
    modality: Literal["speaking", "writing"]
    modalities: list[Literal["speaking", "writing"]] = Field(default_factory=list)
    genre_pair: str
    topic_tags: list[str] = Field(default_factory=list)
    top_error_categories: list[str] = Field(default_factory=list)
    fluency_metrics: dict[str, float] = Field(default_factory=dict)
    friction_flag: bool = False
    stable_today: list[str] = Field(default_factory=list)
    improvement_points: list[str] = Field(default_factory=list, max_length=3)
    tomorrow_review_plan: str = ""
    is_archived: bool = False
    embedding_text: str = ""
    embedding: list[float] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime | None = None

    @field_validator("created_at")
    @classmethod
    def _normalize_created(cls, value: datetime) -> datetime:
        normalized = _ensure_utc(value)
        assert normalized is not None
        return normalized

    @field_validator("updated_at")
    @classmethod
    def _normalize_updated(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc(value)

    def to_mongo_doc(self) -> dict[str, object]:
        """Serialize for MongoDB persistence."""
        doc: dict[str, object] = {
            "_id": str(self.summary_id),
            "summary_id": str(self.summary_id),
            "user_id": str(self.user_id),
            "session_id": str(self.session_id),
            "session_ids": [str(sid) for sid in self.session_ids],
            "session_count": self.session_count,
            "modality": self.modality,
            "modalities": list(self.modalities),
            "genre_pair": self.genre_pair,
            "topic_tags": list(self.topic_tags),
            "top_error_categories": list(self.top_error_categories),
            "fluency_metrics": dict(self.fluency_metrics),
            "friction_flag": self.friction_flag,
            "stable_today": list(self.stable_today),
            "improvement_points": list(self.improvement_points),
            "tomorrow_review_plan": self.tomorrow_review_plan,
            "is_archived": self.is_archived,
            "embedding_text": self.embedding_text,
            "embedding": list(self.embedding),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        if self.local_date:
            doc["local_date"] = self.local_date
        return doc

    @classmethod
    def from_mongo_doc(cls, doc: Mapping[str, object]) -> EpisodicSummaryDocument:
        """Deserialize from MongoDB document."""
        cleaned = dict(doc)
        raw_id = cleaned.pop("_id", None)
        if "summary_id" not in cleaned and raw_id is not None:
            cleaned["summary_id"] = str(raw_id)
        return cls.model_validate(cleaned)


class ContextPoolItem(BaseModel):
    """Single ranked unit selected into the session i+1 or diagnostic watchlist pool."""

    model_config = ConfigDict(extra="forbid")

    unit: LearningUnitDocument
    pool_role: Literal["target_i_plus_1", "consolidated_i"]
    topic_similarity: float
    retrievability: float
    rank_score: float


class SessionContextBundle(BaseModel):
    """Complete i+1 context bundle (17:3 normal or 18:2 downshift) plus separated watchlist."""

    model_config = ConfigDict(extra="forbid")

    calibration_mode: Literal["normal", "downshift"]
    target_slots_budget: Literal[2, 3]
    consolidated_slots_budget: Literal[17, 18]
    consolidated_items: list[ContextPoolItem] = Field(default_factory=list)
    target_items: list[ContextPoolItem] = Field(default_factory=list)
    watchlist_error_nodes: list[ContextPoolItem] = Field(default_factory=list)
    recent_episodic_summaries: list[EpisodicSummaryDocument] = Field(default_factory=list)
    cold_start_fill_count: int = Field(default=0, ge=0)
    cefr_band: str = "B2"

    @property
    def all_i_plus_1_items(self) -> list[ContextPoolItem]:
        """Return combined consolidated + target i+1 pool items."""
        return [*self.consolidated_items, *self.target_items]


class IngestionCandidateError(BaseModel):
    """Candidate error extracted from a session prior to anti-pollution filtering."""

    model_config = ConfigDict(extra="forbid")

    original_span: str
    target_correction: str
    error_category: ErrorCategory
    normalized_pattern: str = ""
    abstract_rule: str = ""
    contrastive_explanation: str = ""
    context_example: str = ""
    severity: Literal["global", "morphosyntactic", "stylistic"] = "morphosyntactic"
    is_recurring: bool = False
    asr_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    online_self_corrected: bool = False
    is_stylistic_only: bool = False
    salience_level: SalienceLevel = SalienceLevel.SALIENT
    noticed: bool = True


class IngestionCandidateChunk(BaseModel):
    """Candidate ActiveChunk extracted from a session prior to filtering."""

    model_config = ConfigDict(extra="forbid")

    canonical_text: str
    syntactic_frame: str = ""
    user_anchor_sentence: str
    cefr_band: str = "B2"
    noticed: bool = True
    used_without_recast: bool = True
    salience_level: SalienceLevel = SalienceLevel.SALIENT


class SessionEndPayload(BaseModel):
    """Input to AtomicIngestionPipeline upon session completion or abandonment."""

    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    user_id: UUID
    modality: Literal["speaking", "writing"]
    session_mode: str = "daily_learning"
    session_track: str = "curated_topics"
    topic_tags: list[str] = Field(default_factory=list)
    audio_duration_sec: float = Field(default=0.0, ge=0.0)
    word_count: int = Field(default=0, ge=0)
    raw_transcript: str = ""
    user_cefr_band: str = "B2"
    user_timezone: str = "America/Sao_Paulo"
    candidate_errors: list[IngestionCandidateError] = Field(default_factory=list)
    candidate_chunks: list[IngestionCandidateChunk] = Field(default_factory=list)
    pre_recorded_error_categories: list[str] = Field(default_factory=list)
    fluency_metrics: dict[str, float] = Field(default_factory=dict)
    max_new_units_per_day: int | None = Field(default=None, ge=0)


class IngestionReport(BaseModel):
    """Structured telemetry report emitted by AtomicIngestionPipeline."""

    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    abandoned: bool = False  # v2: always False — leaving early is not abandonment (p11).
    error_nodes_created: int = 0
    error_nodes_merged: int = 0
    error_nodes_discarded: int = 0
    active_chunks_created: int = 0
    active_chunks_merged: int = 0
    active_chunks_discarded: int = 0
    online_self_repairs_counted: int = 0
    episodic_summary_saved: bool = False
    friction_event_recorded: bool = False
    pending_occurrences_saved: int = 0
    pending_occurrences_promoted: int = 0
    discard_reasons: list[str] = Field(default_factory=list)


class PendingOccurrenceRecord(BaseModel):
    """Error occurrence above the session/daily cap, kept without an FSRS card (v2, p15/p23).

    Stored outside the vector index; promoted to an ErrorNode on later days by priority
    (global > recurring > morphosyntactic) when the daily new-unit budget allows.
    """

    model_config = ConfigDict(extra="forbid")

    occurrence_id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    candidate: IngestionCandidateError
    user_cefr_band: str = "B2"
    origin_mode: str = "daily_learning"
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def _normalize_created(cls, value: datetime) -> datetime:
        normalized = _ensure_utc(value)
        assert normalized is not None
        return normalized


class AffectiveFrictionEvent(BaseModel):
    """Recorded affective friction signal (e.g., abandoned session below threshold)."""

    model_config = ConfigDict(extra="forbid")

    event_id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    session_id: UUID
    reason: str
    modality: Literal["speaking", "writing"]
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def _normalize_created(cls, value: datetime) -> datetime:
        normalized = _ensure_utc(value)
        assert normalized is not None
        return normalized
