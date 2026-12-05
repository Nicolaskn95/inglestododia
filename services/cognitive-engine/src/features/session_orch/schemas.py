"""Pydantic v2 contracts for session creation, 20/60/20 allocation, dashboard, and bootstrap."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from features.auth.schemas import CognitiveProfile
from features.feedback_loop.schemas import (
    FeedbackTurnResponse,
    Stage1PromptResponse,
    Stage2RecastResponse,
)
from features.fsrs_scheduler.schemas import MemoryStage
from features.learner_profile.schemas import SpeechNudgeDTO
from features.memory_rag.schemas import (
    IngestionCandidateChunk,
    IngestionReport,
    NoticingAnnotationBatch,
)
from features.session_orch.tab_adaptation import EnergyMoodState, TabSessionAdaptationDTO

DispatchedFeedbackResponse = Annotated[
    Stage1PromptResponse | Stage2RecastResponse,
    Field(discriminator="stage"),
]


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class SessionMode(StrEnum):
    """Top-level training mode sharing the unified RAG/FSRS core."""

    INTERVIEW_PREP = "interview_prep"
    DAILY_LEARNING = "daily_learning"


class SessionTrack(StrEnum):
    """Specific track within a SessionMode."""

    HR_INTERVIEW = "hr_interview"
    TECH_INTERVIEW = "tech_interview"
    CURATED_TOPICS = "curated_topics"
    FREE_TOPIC = "free_topic"


class SessionType(StrEnum):
    """v2 (model p11, p22): the two kinds of Session.

    free: no clock; the learner's minutes are only an estimate.
    pressure_rehearsal: interview rehearsal defined by the learner; correction after it.
    """

    FREE = "free"
    PRESSURE_REHEARSAL = "pressure_rehearsal"


class RehearsalSpec(BaseModel):
    """Learner-defined interview rehearsal (HR/tech tracks are only presets)."""

    model_config = ConfigDict(extra="forbid")

    context: str = Field(min_length=2, max_length=200)
    role: str = Field(min_length=2, max_length=120)
    interview_type: str = Field(default="general", max_length=80)
    working_language: str = Field(default="English", max_length=40)


class Modality(StrEnum):
    """Active production modality for Block 2."""

    SPEAKING = "speaking"
    WRITING = "writing"


ALLOWED_TRACKS_BY_MODE: dict[SessionMode, frozenset[SessionTrack]] = {
    SessionMode.INTERVIEW_PREP: frozenset({SessionTrack.HR_INTERVIEW, SessionTrack.TECH_INTERVIEW}),
    SessionMode.DAILY_LEARNING: frozenset({SessionTrack.CURATED_TOPICS, SessionTrack.FREE_TOPIC}),
}


class TimeAllocation(BaseModel):
    """Strict 20% warmup / 60% active production / 20% feedback time slice."""

    model_config = ConfigDict(extra="forbid")

    duration_minutes: Literal[5, 10, 15, 20, 30]
    total_seconds: int = Field(gt=0)
    warmup_seconds: int = Field(gt=0)
    production_seconds: int = Field(gt=0)
    feedback_seconds: int = Field(gt=0)
    warmup_pct: Literal[20] = 20
    production_pct: Literal[60] = 60
    feedback_pct: Literal[20] = 20
    warmup_item_cap: int = Field(ge=2, le=5)


class CreateSessionRequest(BaseModel):
    """Validated payload to bootstrap a new daily practice session."""

    model_config = ConfigDict(extra="forbid")

    duration_minutes: Literal[5, 10, 15, 20, 30] = 15
    session_mode: SessionMode
    session_track: SessionTrack
    modality: Modality
    custom_topic: str | None = Field(default=None, max_length=200)
    selected_curated_topic_id: str | None = Field(default=None, max_length=64)
    energy_mood_state: EnergyMoodState | None = None
    session_type: SessionType = SessionType.FREE
    rehearsal_spec: RehearsalSpec | None = None
    explicit_intensity_choice: bool = False
    # v2 (p12): explicit choice for more new content than today's default allows.
    explicit_more_new_units: bool = False

    @model_validator(mode="after")
    def _validate_mode_track_and_custom_topic(self) -> CreateSessionRequest:
        if self.session_type == SessionType.PRESSURE_REHEARSAL and self.rehearsal_spec is None:
            raise ValueError(
                "rehearsal_spec is required when session_type is 'pressure_rehearsal'."
            )
        if self.session_type == SessionType.FREE:
            self.rehearsal_spec = None
        allowed_tracks = ALLOWED_TRACKS_BY_MODE[self.session_mode]
        if self.session_track not in allowed_tracks:
            allowed_names = sorted(t.value for t in allowed_tracks)
            raise ValueError(
                f"Track '{self.session_track.value}' is not valid for mode "
                f"'{self.session_mode.value}'. Allowed tracks: {allowed_names}."
            )

        if self.session_track == SessionTrack.FREE_TOPIC:
            cleaned = (self.custom_topic or "").strip()
            if len(cleaned) < 3:
                raise ValueError(
                    "custom_topic must contain at least 3 non-whitespace characters "
                    "when session_track is 'free_topic'."
                )
            self.custom_topic = cleaned
        else:
            self.custom_topic = None

        if self.session_track != SessionTrack.CURATED_TOPICS:
            self.selected_curated_topic_id = None

        return self


class WarmupItemDTO(BaseModel):
    """Block 1 active-recall challenge DTO (never exposes target_correction)."""

    model_config = ConfigDict(extra="forbid")

    unit_id: UUID
    unit_type: Literal["error_node", "active_chunk"]
    challenge_kind: Literal["active_reformulation", "context_completion", "spontaneous_anchor"] = (
        "active_reformulation"
    )
    category_label: str = "Grammar"
    prompt_instruction: str
    context_cue: str = ""
    structural_tag: str = "[active_recall]"
    days_since_last_seen: int = Field(default=0, ge=0)
    original_span: str = ""
    error_category: str | None = None
    retrievability: float = Field(ge=0.0, le=1.0)
    due_at: datetime
    memory_stage: MemoryStage
    stability_days: float = Field(ge=0.0)


class TargetStructureCue(BaseModel):
    """L2-only structural cue for Block 2 target (+1) items."""

    model_config = ConfigDict(extra="forbid")

    unit_id: UUID
    structural_tag: str
    error_category: str | None = None
    salience_level: str = "salient"


class WordCountTarget(BaseModel):
    """Target word range for Writing Editor sessions."""

    model_config = ConfigDict(extra="forbid")

    min_words: int = Field(ge=20)
    max_words: int = Field(ge=40)


class TurnDurationTargetSec(BaseModel):
    """Target turn duration range for Speaking Studio sessions."""

    model_config = ConfigDict(extra="forbid")

    min_sec: int = Field(ge=20)
    max_sec: int = Field(ge=30)


class ProductionScenarioDTO(BaseModel):
    """Block 2 i+1 production scenario calibrated from consolidated_i + target_i_plus_1."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: UUID = Field(default_factory=uuid4)
    topic_category: str
    topic_title: str
    context_brief: str = ""
    interviewer_persona: str
    opening_prompt: str
    follow_up_prompts: list[str] = Field(default_factory=list)
    support_text: str = ""
    tts_style: str = ""
    cefr_target: str = "B2"
    noticing_annotations: NoticingAnnotationBatch
    calibration_mode: Literal["normal", "downshift"]
    consolidated_count: int = Field(ge=0)
    target_count: int = Field(ge=0, le=3)
    consolidated_ratio_pct: Literal[85, 90] = 85
    target_ratio_pct: Literal[15, 10] = 15
    i_plus_1_target_ratio: float = Field(ge=0.0, le=1.0)
    target_structures: list[TargetStructureCue] = Field(default_factory=list)
    word_count_target: WordCountTarget | None = None
    turn_duration_target_sec: TurnDurationTargetSec | None = None


class FsrsReadinessSnapshot(BaseModel):
    """Aggregated FSRS queue and procedural migration metrics for the home screen."""

    model_config = ConfigDict(extra="forbid")

    due_reviews_today: int = Field(ge=0)
    procedural_memory_pct: int = Field(ge=0, le=100)
    declarative_units_count: int = Field(ge=0)
    procedural_units_count: int = Field(ge=0)
    estimated_review_seconds: int = Field(ge=0)
    calibration_mode: Literal["normal", "downshift"] = "normal"


class CuratedTopicSuggestion(BaseModel):
    """Suggested daily topic calibrated to i+1 and deduplicated over 7 days."""

    model_config = ConfigDict(extra="forbid")

    topic_id: str
    title: str
    category: Literal[
        "everyday_life",
        "current_affairs",
        "technology",
        "opinion_debates",
        "real_world_scenarios",
    ]
    summary: str
    cefr_band: str
    matched_due_targets: int = Field(ge=0)


class GamificationSnapshot(BaseModel):
    """Consistency-focused streak and XP snapshot computed in the user's local timezone."""

    model_config = ConfigDict(extra="forbid")

    current_streak_days: int = Field(default=0, ge=0)
    longest_streak_days: int = Field(default=0, ge=0)
    total_xp: int = Field(default=0, ge=0)
    daily_xp_today: int = Field(default=0, ge=0)
    daily_goal_xp: int = Field(default=100, ge=1)
    completed_today: bool = False
    last_active_local_date: str | None = None
    streak_protected_by_grace: bool = False
    total_practice_days: int = Field(default=0, ge=0)
    highlight_total_days: bool = False


class HomeDashboardResponse(BaseModel):
    """Payload powering the motivational quick-setup home screen."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    cefr_band: str
    timezone: str
    gamification: GamificationSnapshot
    fsrs_readiness: FsrsReadinessSnapshot
    curated_topics: list[CuratedTopicSuggestion] = Field(default_factory=list)
    due_warmup_count: int = Field(ge=0)
    active_error_nodes_count: int = Field(ge=0)
    procedural_units_count: int = Field(ge=0)
    declarative_units_count: int = Field(ge=0)
    procedural_migration_rate: float = Field(ge=0.0, le=1.0)
    recommended_duration_minutes: Literal[5, 10, 15, 20, 30] = 15
    recommended_mode: SessionMode = SessionMode.DAILY_LEARNING
    recommended_track: SessionTrack = SessionTrack.CURATED_TOPICS
    recommended_modality: Modality = Modality.SPEAKING
    today_curated_topic_preview: str
    available_durations: list[Literal[5, 10, 15, 20, 30]] = Field(
        default_factory=lambda: [5, 10, 15, 20, 30]
    )
    cognitive_profile: CognitiveProfile = "standard"
    tab_adaptations: TabSessionAdaptationDTO | None = None


class SessionBootstrapResponse(BaseModel):
    """Complete bootstrapped session contract returned by POST/GET /api/v1/sessions."""

    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    user_id: UUID
    status: Literal["bootstrapped", "in_progress", "completed", "abandoned"] = "bootstrapped"
    active_block: Literal["warmup", "production", "feedback"] = "warmup"
    xp_reward_estimate: int = Field(default=45, ge=0)
    session_mode: SessionMode
    session_track: SessionTrack
    modality: Modality
    custom_topic: str | None = None
    time_allocation: TimeAllocation
    warmup_items: list[WarmupItemDTO] = Field(default_factory=list)
    completed_warmup_ids: list[UUID] = Field(default_factory=list)
    production_scenario: ProductionScenarioDTO
    watchlist_error_ids: list[UUID] = Field(default_factory=list)
    pending_error_nodes: list[FeedbackTurnResponse] = Field(default_factory=list)
    gamification: GamificationSnapshot
    cognitive_profile: CognitiveProfile = "standard"
    energy_mood_state: EnergyMoodState = "stable"
    tab_adaptations: TabSessionAdaptationDTO | None = None
    session_type: SessionType = SessionType.FREE
    rehearsal_spec: RehearsalSpec | None = None
    explicit_choice_warning: str | None = None
    # v2 (p5, p13): one short speaking invitation, or a reconnection message.
    speech_nudge: SpeechNudgeDTO | None = None
    # v2 (p6): first session after an absence longer than the margin starts lighter.
    returning_after_absence: bool = False
    welcome_back_message_pt: str | None = None
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def _normalize_created(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class WarmupSubmitRequest(BaseModel):
    """Learner active-recall response for a Block 1 FSRS warmup item."""

    model_config = ConfigDict(extra="forbid")

    submission_text: str = Field(min_length=1, max_length=600)
    modality: Modality = Modality.WRITING
    response_latency_ms: int = Field(default=0, ge=0)
    hesitation_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    edit_backtrack_count: int = Field(default=0, ge=0)
    hint_used: bool = False

    @field_validator("submission_text")
    @classmethod
    def _validate_submission_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("submission_text must not be empty or whitespace-only.")
        return cleaned


class WarmupEvaluationResponse(BaseModel):
    """Evaluation result for a Block 1 CR warmup item (Rating.Easy structurally forbidden)."""

    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    unit_id: UUID
    is_correct: bool
    fsrs_rating_applied: Literal[1, 2, 3] | None = None
    is_canonical_daily_review: bool | None = None
    new_stability_days: float | None = None
    new_memory_stage: MemoryStage | None = None
    xp_awarded: int = Field(ge=0)
    feedback_turn: DispatchedFeedbackResponse | None = None
    warmup_completed_count: int = Field(ge=0)
    warmup_total_count: int = Field(ge=0)
    block_completed: bool
    next_block: Literal["warmup", "production", "feedback"]
    gamification: GamificationSnapshot


class ProductionTurnTextRequest(BaseModel):
    """Strict JSON payload for a Block 2 Writing Editor production turn."""

    model_config = ConfigDict(extra="forbid")

    submission_text: str = Field(min_length=3, max_length=4000)
    response_latency_ms: int = Field(default=0, ge=0)
    edit_backtrack_count: int = Field(default=0, ge=0)

    @field_validator("submission_text")
    @classmethod
    def _validate_text_min_length(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("submission_text must contain at least 3 non-whitespace characters.")
        return cleaned


class FluencyMetricsDTO(BaseModel):
    """Fluency, ASR confidence, and cognitive friction telemetry for a Block 2 turn."""

    model_config = ConfigDict(extra="forbid")

    asr_confidence: float = Field(ge=0.0, le=1.0)
    hesitation_ratio: float = Field(ge=0.0, le=1.0)
    response_latency_ms: int = Field(ge=0)
    edit_backtrack_count: int = Field(ge=0)
    speech_rate_wpm: float | None = Field(default=None, ge=0.0)
    fluency_summary: str


class ProductionTurnResponse(BaseModel):
    """Multimodal Block 2 turn evaluation with Stage 1 leak-free pending ErrorNodes."""

    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    turn_id: UUID
    turn_number: int = Field(ge=1)
    modality: Modality
    transcript: str
    word_count: int = Field(ge=0)
    fluency_metrics: FluencyMetricsDTO
    interlocutor_followup: str
    noticing_annotations: NoticingAnnotationBatch
    pending_error_nodes: list[DispatchedFeedbackResponse] = Field(
        default_factory=list, max_length=3
    )
    chunks_noticed_count: int = Field(default=0, ge=0)
    xp_awarded: int = Field(ge=0)
    ready_for_feedback_block: bool
    gamification: GamificationSnapshot


class TtsSynthesizeRequest(BaseModel):
    """Validated payload to synthesize interlocutor prompt speech audio (WAV)."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=600)
    persona: Literal["hr_recruiter", "tech_interviewer", "daily_partner"] = "daily_partner"

    @field_validator("text")
    @classmethod
    def _validate_text_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("text must not be empty or whitespace-only.")
        return cleaned


class CompleteSessionRequest(BaseModel):
    """Request body for POST /api/v1/sessions/{session_id}/complete."""

    model_config = ConfigDict(extra="forbid")

    force_early_exit: bool = False


class MigratedUnitDTO(BaseModel):
    """Unit that migrated from declarative to procedural memory (stability >= 21d, 0 lapses)."""

    model_config = ConfigDict(extra="forbid")

    unit_id: UUID
    unit_type: Literal["error_node", "active_chunk"]
    canonical_text: str
    stability_days: float = Field(ge=0.0)
    lapses: int = Field(ge=0)


class ImprovementPointDTO(BaseModel):
    """Exact diagnostic improvement point (1 to 3 items) across grammar, collocation, or fluency."""

    model_config = ConfigDict(extra="forbid")

    dimension: Literal["grammar", "collocation", "fluency_hesitation"]
    title: str
    detail: str
    example_span: str | None = None
    target_form: str | None = None


class TomorrowReviewItemDTO(BaseModel):
    """Single priority item scheduled for tomorrow's FSRS active-recall warmup."""

    model_config = ConfigDict(extra="forbid")

    unit_id: UUID
    unit_type: Literal["error_node", "active_chunk"]
    label: str
    due_at: datetime
    estimated_seconds: int = Field(ge=3, le=9)
    retrievability_pct: int = Field(ge=0, le=100)


class TomorrowsFsrsPlanDTO(BaseModel):
    """Forecast of units scheduled for tomorrow's FSRS review queue."""

    model_config = ConfigDict(extra="forbid")

    due_tomorrow_count: int = Field(ge=0)
    estimated_duration_seconds: int = Field(ge=0)
    priority_items: list[TomorrowReviewItemDTO] = Field(default_factory=list, max_length=5)


class DailyDiagnosticSummaryResponse(BaseModel):
    """Motivating end-of-session diagnostic summary returned by /complete and /summary."""

    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    status: Literal["completed", "abandoned"]
    duration_minutes: Literal[5, 10, 15, 20, 30]
    session_mode: SessionMode
    session_track: SessionTrack
    modality: Modality
    active_production_seconds: float = Field(ge=0.0)
    word_count: int = Field(ge=0)
    xp_earned_session: int = Field(ge=0)
    migrated_to_procedural: list[MigratedUnitDTO] = Field(default_factory=list)
    top_improvement_points: list[ImprovementPointDTO] = Field(min_length=1, max_length=3)
    tomorrows_fsrs_plan: TomorrowsFsrsPlanDTO
    gamification: GamificationSnapshot
    ingestion_report: IngestionReport
    completed_at: datetime

    @field_validator("completed_at")
    @classmethod
    def _normalize_completed(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class SessionDocument(BaseModel):
    """Persisted session document in MongoDB collection sessions."""

    model_config = ConfigDict(extra="forbid")

    session_id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    status: Literal["bootstrapped", "in_progress", "completed", "abandoned"] = "bootstrapped"
    active_block: Literal["warmup", "production", "feedback"] = "warmup"
    xp_reward_estimate: int = Field(default=45, ge=0)
    xp_earned: int = Field(default=0, ge=0)
    session_mode: SessionMode
    session_track: SessionTrack
    modality: Modality
    custom_topic: str | None = None
    cefr_band: str = "B2"
    topic_tags: list[str] = Field(default_factory=list)
    time_allocation: TimeAllocation
    warmup_items: list[WarmupItemDTO] = Field(default_factory=list)
    production_scenario: ProductionScenarioDTO
    watchlist_error_ids: list[UUID] = Field(default_factory=list)
    completed_warmup_ids: list[UUID] = Field(default_factory=list)
    migrated_unit_ids_today: list[UUID] = Field(default_factory=list)
    turn_count: int = Field(default=0, ge=0)
    active_production_seconds: float = Field(default=0.0, ge=0.0)
    word_count: int = Field(default=0, ge=0)
    recorded_hesitation_ratios: list[float] = Field(default_factory=list)
    recorded_speech_rates_wpm: list[float] = Field(default_factory=list)
    recorded_backtracks: int = Field(default=0, ge=0)
    detected_chunks_buffer: list[IngestionCandidateChunk] = Field(default_factory=list)
    pending_error_node_ids: list[UUID] = Field(default_factory=list)
    deferred_error_node_ids: list[UUID] = Field(default_factory=list)
    energy_mood_declared: bool = False
    diagnostic_summary: DailyDiagnosticSummaryResponse | None = None
    gamification: GamificationSnapshot
    cognitive_profile: CognitiveProfile = "standard"
    energy_mood_state: EnergyMoodState = "stable"
    tab_adaptations: TabSessionAdaptationDTO | None = None
    session_type: SessionType = SessionType.FREE
    rehearsal_spec: RehearsalSpec | None = None
    explicit_choice_warning: str | None = None
    # v2 (p5, p13): one short speaking invitation, or a reconnection message.
    speech_nudge: SpeechNudgeDTO | None = None
    # v2 (p6): first session after an absence longer than the margin starts lighter.
    returning_after_absence: bool = False
    welcome_back_message_pt: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None

    @field_validator("created_at", "updated_at")
    @classmethod
    def _normalize_dt(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @field_validator("completed_at")
    @classmethod
    def _normalize_completed_at(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc(value) if value is not None else None

    def to_bootstrap_response(
        self,
        *,
        pending_error_nodes: list[FeedbackTurnResponse] | None = None,
    ) -> SessionBootstrapResponse:
        """Project persisted session to public API response DTO."""
        return SessionBootstrapResponse(
            session_id=self.session_id,
            user_id=self.user_id,
            status=self.status,
            active_block=self.active_block,
            xp_reward_estimate=self.xp_reward_estimate,
            session_mode=self.session_mode,
            session_track=self.session_track,
            modality=self.modality,
            custom_topic=self.custom_topic,
            time_allocation=self.time_allocation,
            warmup_items=self.warmup_items,
            completed_warmup_ids=self.completed_warmup_ids,
            production_scenario=self.production_scenario,
            watchlist_error_ids=self.watchlist_error_ids,
            pending_error_nodes=pending_error_nodes or [],
            gamification=self.gamification,
            cognitive_profile=self.cognitive_profile,
            energy_mood_state=self.energy_mood_state,
            tab_adaptations=self.tab_adaptations,
            session_type=self.session_type,
            rehearsal_spec=self.rehearsal_spec,
            explicit_choice_warning=self.explicit_choice_warning,
            speech_nudge=self.speech_nudge,
            returning_after_absence=self.returning_after_absence,
            welcome_back_message_pt=self.welcome_back_message_pt,
            created_at=self.created_at,
        )
