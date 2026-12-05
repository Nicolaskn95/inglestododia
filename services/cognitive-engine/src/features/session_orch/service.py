"""Session orchestration domain service uniting FSRS warmup, i+1 RAG, and Noticing."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal, cast
from uuid import UUID, uuid4

from fsrs import Rating

from core.clock import ClockPort
from core.config import get_settings
from core.embeddings import EmbeddingPort
from core.exceptions import (
    InvalidStateTransitionError,
    ResourceNotFoundError,
)
from core.gemini_client import GeminiDetectedErrorItem, GeminiPort, TabPromptContext
from features.auth.schemas import CognitiveProfile
from features.explicit_choice.policy import ExplicitChoiceKind, warning_for
from features.feedback_loop.hint_guard import (
    assert_no_target_leak_in_payload,
    build_tab_feedback_note_pt,
    build_word_bank_cues,
    filter_safe_word_bank_cues,
    normalize_text,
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
)
from features.feedback_loop.state_machine import FeedbackStateMachine
from features.fsrs_scheduler.rating_mapper import compute_fsrs_rating
from features.fsrs_scheduler.scheduler_port import FSRSSchedulerPort
from features.fsrs_scheduler.schemas import (
    FSRSCardState,
    MemoryStage,
    PerformanceSignals,
    TaskMeasureType,
)
from features.fsrs_scheduler.service import FSRSSchedulerService
from features.learner_profile.policy import (
    WELCOME_BACK_MESSAGE_PT,
    compute_speech_share,
    decide_speech_nudge,
    is_returning_after_absence,
)
from features.learner_profile.service import load_learner_profile, save_learner_profile
from features.memory_rag.ingestion import (
    ERROR_DEDUP_MIN_COSINE,
    FILLER_ONLY_TOKENS,
    MAX_CONTEXT_EXAMPLES_FIFO,
    MAX_ERROR_NODES_PER_SESSION,
    MIN_ASR_CONFIDENCE,
    AtomicIngestionPipeline,
    is_mechanical_qwerty_typo,
)
from features.memory_rag.noticing_engine import (
    NoticingEngine,
    count_tokens,
    resolve_highlight_style,
)
from features.memory_rag.repository import MemoryRAGRepositoryPort, compute_unit_retrievability
from features.memory_rag.schemas import (
    HighlightStyle,
    IngestionCandidateChunk,
    IngestionCandidateError,
    LearningUnitDocument,
    NoticingAnnotationBatch,
    NoticingSpan,
    NoticingSpanRecord,
    PendingOccurrenceRecord,
    SalienceLevel,
    SessionEndPayload,
    UnitType,
)
from features.session_orch.gamification import (
    XP_PRODUCTION_TURN,
    XP_SELF_REPAIR,
    XP_SESSION_COMPLETE,
    XP_SESSION_START,
    XP_WARMUP_GOOD,
    XP_WARMUP_HARD,
    apply_consistency_xp,
    build_gamification_snapshot,
    local_date_str,
)
from features.session_orch.schemas import (
    CompleteSessionRequest,
    CreateSessionRequest,
    CuratedTopicSuggestion,
    DailyDiagnosticSummaryResponse,
    FluencyMetricsDTO,
    FsrsReadinessSnapshot,
    HomeDashboardResponse,
    ImprovementPointDTO,
    MigratedUnitDTO,
    Modality,
    ProductionScenarioDTO,
    ProductionTurnResponse,
    SessionBootstrapResponse,
    SessionDocument,
    SessionMode,
    SessionTrack,
    SessionType,
    TargetStructureCue,
    TomorrowReviewItemDTO,
    TomorrowsFsrsPlanDTO,
    TtsSynthesizeRequest,
    TurnDurationTargetSec,
    WarmupEvaluationResponse,
    WarmupItemDTO,
    WarmupSubmitRequest,
    WordCountTarget,
)
from features.session_orch.tab_adaptation import (
    TAB_PACING_GUARD_SESSIONS_THRESHOLD,
    EnergyMoodState,
    build_tab_feedback_scaffolds,
    build_tab_prompt_context,
    build_tab_session_adaptation,
)
from features.session_orch.time_allocator import allocate_session_time
from features.session_orch.topic_curator import (
    curate_session_topic,
    list_suggested_curated_topics,
)

CuratedCategory = Literal[
    "everyday_life",
    "current_affairs",
    "technology",
    "opinion_debates",
    "real_world_scenarios",
]
DispatchedErrorPair = tuple[Stage1PromptResponse | Stage2RecastResponse, SalienceLevel]

_WORD_COUNT_TARGETS: dict[int, tuple[int, int]] = {
    5: (45, 70),
    10: (100, 130),
    15: (130, 170),
    20: (160, 210),
    30: (200, 250),
}

_TURN_DURATION_TARGETS: dict[int, tuple[int, int]] = {
    5: (20, 45),
    10: (30, 60),
    15: (45, 60),
    20: (45, 90),
    30: (60, 90),
}

_XP_ESTIMATES: dict[int, int] = {
    5: 20,
    10: 30,
    15: 45,
    20: 60,
    30: 90,
}

_CHUNK_PLACEHOLDER_WORDS: frozenset[str] = frozenset({"someone", "something", "somebody"})

_TTS_PERSONA_CONFIG: dict[str, tuple[str, str]] = {
    "hr_recruiter": (
        "Kore",
        "warm, professional recruiter, clear American English, natural conversational pace",
    ),
    "tech_interviewer": (
        "Charon",
        "calm, analytical senior engineer, crisp articulation, collaborative tone",
    ),
    "daily_partner": (
        "Aoede",
        "friendly, curious native speaker, expressive and clear",
    ),
}

_REDUCED_FORM_PATTERNS: tuple[tuple[str, SalienceLevel, str, str], ...] = (
    (
        r"\bwho'd\b",
        SalienceLevel.CONTRACTED,
        "[contraction: who'd]",
        "who'd -> who had vs. who would",
    ),
    (
        r"\b(i've|you've|we've|they've)\b",
        SalienceLevel.CONTRACTED,
        "[have + past participle]",
        "contracted 've -> have (present perfect)",
    ),
    (
        r"\b(i'd|you'd|he'd|she'd|we'd|they'd)\b",
        SalienceLevel.CONTRACTED,
        "[contraction: 'd]",
        "contracted 'd -> had vs. would",
    ),
    (
        r"\b(hasn't|haven't|didn't|wouldn't|couldn't|shouldn't|won't|can't)\b",
        SalienceLevel.CONTRACTED,
        "[negative auxiliary contraction]",
        "reduced negative auxiliary contraction",
    ),
    (
        r"\b(i'll|you'll|we'll|they'll)\b",
        SalienceLevel.CONTRACTED,
        "[contraction: 'll]",
        "contracted 'll -> will (future/modal)",
    ),
    (
        r"\b(their|there)\b",
        SalienceLevel.HOMOPHONOUS,
        "[homophone: their/there]",
        "their (possessive) vs. there (location)",
    ),
)


@dataclass(frozen=True)
class _EvaluatedErrorCandidate:
    item: GeminiDetectedErrorItem
    embedding_text: str
    embedding: list[float]
    is_recurring: bool


def _truncate_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words])


def _is_filler_only(text: str) -> bool:
    tokens = tokenize_normalized(text)
    return bool(tokens) and all(tok in FILLER_ONLY_TOKENS for tok in tokens)


def _overlaps_any(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start < r_end and end > r_start for r_start, r_end in ranges)


def _build_error_embedding_text(item: GeminiDetectedErrorItem) -> str:
    pattern = item.normalized_pattern.strip() or item.original_span.strip()
    rule = item.abstract_rule.strip() or item.error_category.value
    raw = (
        f"[{item.error_category.value}] gap: {pattern} "
        f"| target: {rule} | anchor: {item.target_correction.strip()}"
    )
    return _truncate_words(raw, 120)


def _build_warmup_instruction(unit: LearningUnitDocument) -> str:
    """Build a Block 1 active-recall challenge instruction without leaking target_correction."""
    if unit.unit_type == UnitType.ERROR_NODE:
        category = (
            unit.error_category.value.replace("_", " ")
            if unit.error_category is not None
            else "grammar"
        )
        return (
            f"Reformulate this {category} structure in your own words without repeating the gap: "
            f'"{unit.original_span}"'
        )
    frame = unit.syntactic_frame or unit.canonical_text
    return (
        f'Produce a fresh sentence in English using the structure "{frame}" '
        "in a work or daily-life context."
    )


def _warmup_category_label(unit: LearningUnitDocument) -> str:
    if unit.error_category is not None:
        return unit.error_category.value.replace("_", " ").title()
    return "Active Chunk"


def _warmup_structural_tag(unit: LearningUnitDocument) -> str:
    if unit.syntactic_frame:
        return f"[{unit.syntactic_frame}]"
    if unit.error_category is not None:
        return f"[{unit.error_category.value}]"
    return "[active_chunk]"


def _resolve_cognitive_profile(
    profile: Mapping[str, object] | None,
    requested: CognitiveProfile | None,
) -> CognitiveProfile:
    if requested is not None and requested != "standard":
        return requested
    if profile is not None:
        raw_profile = profile.get("cognitive_profile")
        if raw_profile in ("standard", "tab_support"):
            return cast(CognitiveProfile, raw_profile)
    return requested or "standard"


def _streak_grace_days(cognitive_profile: CognitiveProfile) -> int:
    """v2 (p6): the absence margin applies to every profile (configurable)."""
    _ = cognitive_profile
    return get_settings().streak_grace_days


def _parse_session_created_at(raw_created: object) -> datetime | None:
    if isinstance(raw_created, datetime):
        return raw_created.replace(tzinfo=UTC) if raw_created.tzinfo is None else raw_created
    if isinstance(raw_created, str) and raw_created.strip():
        try:
            parsed = datetime.fromisoformat(raw_created.strip())
            return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed
        except ValueError:
            return None
    return None


class SessionOrchestrationService:
    """Coordinates home dashboard, 20/60/20 session bootstrap, warmup, production, and TTS."""

    def __init__(
        self,
        repository: MemoryRAGRepositoryPort,
        embedding_provider: EmbeddingPort,
        gemini_client: GeminiPort,
        fsrs_scheduler: FSRSSchedulerPort,
        noticing_engine: NoticingEngine,
        clock: ClockPort,
        feedback_state_machine: FeedbackStateMachine | None = None,
        fsrs_service: FSRSSchedulerService | None = None,
    ) -> None:
        self._repository: MemoryRAGRepositoryPort = repository
        self._embedding_provider: EmbeddingPort = embedding_provider
        self._gemini_client: GeminiPort = gemini_client
        self._fsrs_scheduler: FSRSSchedulerPort = fsrs_scheduler
        self._noticing_engine: NoticingEngine = noticing_engine
        self._clock: ClockPort = clock
        self._fsrs_service: FSRSSchedulerService = fsrs_service or FSRSSchedulerService(
            scheduler=fsrs_scheduler,
            clock=clock,
            review_log_store=repository,
        )
        self._feedback_state_machine: FeedbackStateMachine = (
            feedback_state_machine
            or FeedbackStateMachine(
                repository=repository,
                gemini_client=gemini_client,
                fsrs_service=self._fsrs_service,
                clock=clock,
            )
        )
        self._ingestion_pipeline: AtomicIngestionPipeline = AtomicIngestionPipeline(
            repository=repository,
            embedding_provider=embedding_provider,
            clock=clock,
            scheduler=fsrs_scheduler,
        )

    async def _count_sessions_on_local_date(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        user_timezone: str,
    ) -> int:
        today_local = local_date_str(now_utc, user_timezone)
        recent_sessions = await self._repository.list_recent_sessions(user_id=user_id, limit=50)
        count = 0
        for sess in recent_sessions:
            created_dt = _parse_session_created_at(sess.get("created_at"))
            if created_dt is not None and local_date_str(created_dt, user_timezone) == today_local:
                count += 1
        return count

    async def _sessions_on_local_date(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        user_timezone: str,
    ) -> list[dict[str, object]]:
        today_local = local_date_str(now_utc, user_timezone)
        recent_sessions = await self._repository.list_recent_sessions(user_id=user_id, limit=50)
        todays: list[dict[str, object]] = []
        for sess in recent_sessions:
            created_dt = _parse_session_created_at(sess.get("created_at"))
            if created_dt is not None and local_date_str(created_dt, user_timezone) == today_local:
                todays.append(sess)
        return todays

    async def _resume_pending_cycles(self, *, user_id: UUID) -> list[UUID]:
        """v2 (p17): unfinished correction cycles come back first, without penalty."""
        units = await self._repository.list_learning_units(user_id, unit_type=UnitType.ERROR_NODE)
        pending = [
            unit
            for unit in units
            if unit.feedback_state in {FeedbackState.PROMPTED, FeedbackState.RECAST_SHOWN}
        ]
        pending.sort(key=lambda unit: unit.updated_at)
        return [unit.unit_id for unit in pending]

    async def _dispatch_session_feedback(
        self,
        *,
        session_doc: SessionDocument,
        user_id: UUID,
        error_node_id: UUID,
        error_category: ErrorCategory,
        modality: Literal["speaking", "writing"],
    ) -> Stage1PromptResponse:
        if session_doc.cognitive_profile != "tab_support":
            return await self._feedback_state_machine.dispatch_stage1_prompt(
                user_id=user_id,
                error_node_id=error_node_id,
                modality=modality,
            )
        session_cefr = (
            session_doc.tab_adaptations.cefr_band
            if session_doc.tab_adaptations is not None
            else session_doc.production_scenario.cefr_target
        )
        gentle_support, supportive_note_pt, word_bank_cues = build_tab_feedback_scaffolds(
            error_category=error_category,
            energy_mood_state=session_doc.energy_mood_state,
            cefr_band=session_cefr,
        )
        tab_context = build_tab_prompt_context(session_doc.tab_adaptations) or TabPromptContext(
            enabled=True,
            energy_mood_state=session_doc.energy_mood_state,
        )
        return await self._feedback_state_machine.dispatch_stage1_prompt(
            user_id=user_id,
            error_node_id=error_node_id,
            modality=modality,
            gentle_support=gentle_support,
            supportive_note_pt=supportive_note_pt,
            word_bank_cues=word_bank_cues,
            tab_context=tab_context,
        )

    async def get_home_dashboard(
        self,
        *,
        user_id: UUID,
        default_cefr_band: str,
        default_timezone: str,
        cognitive_profile: CognitiveProfile | None = None,
    ) -> HomeDashboardResponse:
        """Assemble cognitive memory progress, due warmup count, streak, and daily topic preview."""
        now_utc = self._clock.now_utc()
        profile = await self._repository.get_user_profile(user_id)
        resolved_profile = _resolve_cognitive_profile(profile, cognitive_profile)
        if resolved_profile == "tab_support":
            learner_profile = await load_learner_profile(self._repository, user_id)
            if learner_profile.preferences.adaptations_disabled:
                resolved_profile = "standard"
        grace_days = _streak_grace_days(resolved_profile)
        cefr_band = (
            str(profile["cefr_band"])
            if profile and isinstance(profile.get("cefr_band"), str)
            else default_cefr_band
        )
        user_timezone = (
            str(profile["timezone"])
            if profile and isinstance(profile.get("timezone"), str)
            else default_timezone
        )

        raw_gamification = await self._repository.get_gamification(user_id)
        gamification = build_gamification_snapshot(
            raw_gamification,
            now_utc=now_utc,
            user_timezone=user_timezone,
            streak_grace_days=grace_days,
        )

        all_units = await self._repository.list_learning_units(user_id)
        procedural_count = sum(1 for u in all_units if u.memory_stage == MemoryStage.PROCEDURAL)
        declarative_count = sum(1 for u in all_units if u.memory_stage == MemoryStage.DECLARATIVE)
        active_error_nodes = sum(
            1
            for u in all_units
            if u.unit_type == UnitType.ERROR_NODE and u.feedback_state != FeedbackState.RESOLVED
        )
        total_units = procedural_count + declarative_count
        migration_rate = round(procedural_count / total_units, 4) if total_units > 0 else 0.0

        due_warmup = await self._repository.list_due_warmup_units(
            user_id=user_id,
            now_utc=now_utc,
            limit=50,
            fsrs_factor=self._fsrs_scheduler.fsrs_factor,
            fsrs_decay=self._fsrs_scheduler.fsrs_decay,
        )

        recent_summaries = await self._repository.list_recent_episodic_summaries(
            user_id=user_id,
            limit=7,
            within_days=7,
            now_utc=now_utc,
        )
        recent_tags = [tag for summary in recent_summaries for tag in summary.topic_tags]
        suggested_topics = list_suggested_curated_topics(
            now_utc=now_utc,
            recent_topic_tags=recent_tags,
            limit=3,
        )
        preview_topic = suggested_topics[0]
        friction_7d = await self._repository.count_friction_events_last_days(
            user_id=user_id,
            now_utc=now_utc,
            days=7,
        )
        calibration_mode: Literal["normal", "downshift"] = (
            "downshift" if friction_7d >= 1 else "normal"
        )
        estimated_review_seconds = sum(
            9 if retrievability < 0.90 else 3 for _, retrievability in due_warmup
        )
        matched_due_targets = min(3, active_error_nodes)

        if resolved_profile == "tab_support":
            sessions_today = await self._count_sessions_on_local_date(
                user_id=user_id,
                now_utc=now_utc,
                user_timezone=user_timezone,
            )
            tab_adaptations, _ = build_tab_session_adaptation(
                energy_mood_state="stable",
                duration_minutes=15,
                sessions_today=sessions_today,
                session_track=SessionTrack.CURATED_TOPICS.value,
                cefr_band=cefr_band,
            )
        else:
            tab_adaptations = None
        # v2 (p11): the 5-minute option is available for every profile.
        available_durations: list[Literal[5, 10, 15, 20, 30]] = [5, 10, 15, 20, 30]

        return HomeDashboardResponse(
            user_id=user_id,
            cefr_band=cefr_band,
            timezone=user_timezone,
            gamification=gamification,
            fsrs_readiness=FsrsReadinessSnapshot(
                due_reviews_today=len(due_warmup),
                procedural_memory_pct=round(migration_rate * 100),
                declarative_units_count=declarative_count,
                procedural_units_count=procedural_count,
                estimated_review_seconds=estimated_review_seconds,
                calibration_mode=calibration_mode,
            ),
            curated_topics=[
                CuratedTopicSuggestion(
                    topic_id=topic.topic_id,
                    title=topic.title,
                    category=cast(CuratedCategory, topic.category),
                    summary=topic.description,
                    cefr_band=cefr_band,
                    matched_due_targets=matched_due_targets,
                )
                for topic in suggested_topics
            ],
            due_warmup_count=len(due_warmup),
            active_error_nodes_count=active_error_nodes,
            procedural_units_count=procedural_count,
            declarative_units_count=declarative_count,
            procedural_migration_rate=migration_rate,
            recommended_duration_minutes=15,
            recommended_mode=SessionMode.DAILY_LEARNING,
            recommended_track=SessionTrack.CURATED_TOPICS,
            recommended_modality=Modality.SPEAKING,
            today_curated_topic_preview=preview_topic.title,
            available_durations=available_durations,
            cognitive_profile=resolved_profile,
            tab_adaptations=tab_adaptations,
        )

    async def create_session(
        self,
        *,
        user_id: UUID,
        request: CreateSessionRequest,
        default_cefr_band: str,
        default_timezone: str,
        cognitive_profile: CognitiveProfile | None = None,
    ) -> SessionBootstrapResponse:
        """Bootstrap a complete 20/60/20 session with FSRS warmup and calibrated i+1 scenario."""
        now_utc = self._clock.now_utc()
        profile = await self._repository.get_user_profile(user_id)
        resolved_profile = _resolve_cognitive_profile(profile, cognitive_profile)
        learner_profile = await load_learner_profile(self._repository, user_id)
        if resolved_profile == "tab_support" and learner_profile.preferences.adaptations_disabled:
            # v2 (p12): the learner explicitly turned adaptations off; TAB stays declared.
            resolved_profile = "standard"
        is_tab = resolved_profile == "tab_support"
        grace_days = _streak_grace_days(resolved_profile)
        cefr_band = (
            str(profile["cefr_band"])
            if profile and isinstance(profile.get("cefr_band"), str)
            else default_cefr_band
        )
        user_timezone = (
            str(profile["timezone"])
            if profile and isinstance(profile.get("timezone"), str)
            else default_timezone
        )

        time_allocation = allocate_session_time(request.duration_minutes)
        sessions_today_docs = await self._sessions_on_local_date(
            user_id=user_id, now_utc=now_utc, user_timezone=user_timezone
        )
        resolved_energy_mood: EnergyMoodState = "stable"
        mood_declared = False
        if is_tab:
            # v2 (p13, p25): the day's state is asked once per local day and reused by
            # every session that day; without an answer the default is "stable".
            earlier_mood = next(
                (
                    str(doc.get("energy_mood_state"))
                    for doc in sessions_today_docs
                    if doc.get("energy_mood_declared") is True
                    and doc.get("energy_mood_state") in {"low_energy", "stable", "accelerated"}
                ),
                None,
            )
            if request.energy_mood_state is not None:
                resolved_energy_mood = request.energy_mood_state
                mood_declared = True
            elif earlier_mood is not None:
                resolved_energy_mood = cast(EnergyMoodState, earlier_mood)
                mood_declared = True

        # v2 (p12): explicit choices override evidence defaults, with a short warning.
        explicit_warnings: list[str] = []
        is_rehearsal = request.session_type == SessionType.PRESSURE_REHEARSAL
        guard_would_apply = is_tab and (
            resolved_energy_mood == "accelerated"
            or len(sessions_today_docs) >= TAB_PACING_GUARD_SESSIONS_THRESHOLD
        )
        intensity_override = False
        if is_tab and is_rehearsal and resolved_energy_mood != "stable":
            intensity_override = True
            await self._repository.record_explicit_choice(
                user_id=user_id,
                kind=ExplicitChoiceKind.PRESSURE_REHEARSAL_TAB.value,
                created_at=now_utc,
                context={"energy_mood_state": resolved_energy_mood},
            )
            explicit_warnings.append(warning_for(ExplicitChoiceKind.PRESSURE_REHEARSAL_TAB))
        elif guard_would_apply and request.explicit_intensity_choice:
            intensity_override = True
            await self._repository.record_explicit_choice(
                user_id=user_id,
                kind=ExplicitChoiceKind.INTENSITY_ON_ACCELERATED.value,
                created_at=now_utc,
                context={
                    "energy_mood_state": resolved_energy_mood,
                    "sessions_today": len(sessions_today_docs),
                },
            )
            explicit_warnings.append(warning_for(ExplicitChoiceKind.INTENSITY_ON_ACCELERATED))

        # v2 (p6): after an absence longer than the margin, the first session is lighter.
        raw_gamification_before = await self._repository.get_gamification(user_id)
        last_active_raw = (
            raw_gamification_before.get("last_active_local_date")
            if raw_gamification_before
            else None
        )
        today_local = date.fromisoformat(local_date_str(now_utc, user_timezone))
        returning_after_absence = is_returning_after_absence(
            last_active_local_date=(
                date.fromisoformat(last_active_raw) if isinstance(last_active_raw, str) else None
            ),
            today_local=today_local,
            streak_grace_days=grace_days,
        )

        recent_summaries = await self._repository.list_recent_episodic_summaries(
            user_id=user_id,
            limit=7,
            within_days=7,
            now_utc=now_utc,
        )
        recent_tags = [tag for summary in recent_summaries for tag in summary.topic_tags]
        curated = curate_session_topic(
            session_mode=request.session_mode,
            session_track=request.session_track,
            now_utc=now_utc,
            recent_topic_tags=recent_tags,
            custom_topic=request.custom_topic,
            selected_curated_topic_id=request.selected_curated_topic_id,
        )

        if request.rehearsal_spec is not None:
            # v2 (p22): the learner defines the interview; HR/tech tracks are only presets.
            spec = request.rehearsal_spec
            curated = curated.model_copy(
                update={
                    "title": f"Interview rehearsal: {spec.role} — {spec.context}"[:120],
                    "description": (
                        f"Pressure rehearsal of a {spec.interview_type} interview for the role "
                        f"'{spec.role}' at '{spec.context}', conducted in {spec.working_language}. "
                        "Ask one question at a time and keep a realistic interview pace."
                    ),
                    "tags": [*curated.tags, "pressure_rehearsal"],
                }
            )

        topic_query = f"{curated.title} — {curated.description}"
        topic_embedding = (await self._embedding_provider.embed_texts([topic_query]))[0]

        context_bundle = await self._repository.build_session_context(
            user_id=user_id,
            topic_embedding=topic_embedding,
            now_utc=now_utc,
            fsrs_factor=self._fsrs_scheduler.fsrs_factor,
            fsrs_decay=self._fsrs_scheduler.fsrs_decay,
            cefr_band=cefr_band,
        )

        due_pairs = await self._repository.list_due_warmup_units(
            user_id=user_id,
            now_utc=now_utc,
            limit=time_allocation.warmup_item_cap,
            fsrs_factor=self._fsrs_scheduler.fsrs_factor,
            fsrs_decay=self._fsrs_scheduler.fsrs_decay,
        )
        warmup_items = [
            WarmupItemDTO(
                unit_id=unit.unit_id,
                unit_type=unit.unit_type.value,
                challenge_kind=(
                    "active_reformulation"
                    if unit.unit_type == UnitType.ERROR_NODE
                    else "spontaneous_anchor"
                ),
                category_label=_warmup_category_label(unit),
                prompt_instruction=_build_warmup_instruction(unit),
                context_cue=unit.original_span or unit.canonical_text,
                structural_tag=_warmup_structural_tag(unit),
                days_since_last_seen=(
                    max(0, int((now_utc - unit.fsrs.last_review_at).total_seconds() // 86400))
                    if unit.fsrs.last_review_at is not None
                    else 0
                ),
                original_span=unit.original_span,
                error_category=unit.error_category.value if unit.error_category else None,
                retrievability=round(retrievability, 4),
                due_at=unit.fsrs.due_at,
                memory_stage=unit.memory_stage,
                stability_days=round(unit.fsrs.stability, 2),
            )
            for unit, retrievability in due_pairs
        ]

        if is_tab:
            tab_adaptations, active_target_items = build_tab_session_adaptation(
                energy_mood_state=resolved_energy_mood,
                duration_minutes=request.duration_minutes,
                sessions_today=len(sessions_today_docs),
                explicit_intensity_choice=intensity_override,
                session_track=request.session_track.value,
                cefr_band=cefr_band,
                consolidated_items=context_bundle.consolidated_items,
                target_items=context_bundle.target_items,
            )
            tab_context = build_tab_prompt_context(tab_adaptations)
        else:
            tab_adaptations = None
            active_target_items = list(context_bundle.target_items)
            tab_context = None

        restricts_new_units = (
            returning_after_absence
            or len(active_target_items) < len(context_bundle.target_items)
            or context_bundle.calibration_mode == "downshift"
        )
        if request.explicit_more_new_units and restricts_new_units:
            await self._repository.record_explicit_choice(
                user_id=user_id,
                kind=ExplicitChoiceKind.MORE_NEW_UNITS.value,
                created_at=now_utc,
                context={
                    "returning_after_absence": returning_after_absence,
                    "default_targets": len(active_target_items),
                },
            )
            explicit_warnings.append(warning_for(ExplicitChoiceKind.MORE_NEW_UNITS))
            active_target_items = list(context_bundle.target_items)
        elif returning_after_absence:
            # Only consolidation today; overdue reviews keep flowing within the daily cap.
            active_target_items = []

        speech_nudge = decide_speech_nudge(
            speech_share=compute_speech_share(
                await self._repository.list_recent_sessions(user_id=user_id, limit=100),
                now_utc=now_utc,
            ),
            threshold=get_settings().speech_nudge_threshold,
            modality=request.modality.value,
            is_tab=is_tab,
            energy_mood_state=resolved_energy_mood,
            nudge_state=learner_profile.speech_nudge,
            motivations=learner_profile.motivations,
            now_utc=now_utc,
        )

        consolidated_texts = [
            item.unit.canonical_text for item in context_bundle.consolidated_items
        ]
        target_texts = [
            item.unit.abstract_rule or item.unit.canonical_text for item in active_target_items
        ]
        episodic_notes = [
            summary.embedding_text for summary in context_bundle.recent_episodic_summaries[:2]
        ]

        if tab_context is not None:
            generated = await self._gemini_client.generate_production_scenario(
                session_mode=request.session_mode.value,
                session_track=request.session_track.value,
                modality=request.modality.value,
                topic_title=curated.title,
                topic_description=curated.description,
                cefr_band=cefr_band,
                consolidated_items=consolidated_texts,
                target_items=target_texts,
                episodic_notes=episodic_notes,
                tab_context=tab_context,
            )
        else:
            generated = await self._gemini_client.generate_production_scenario(
                session_mode=request.session_mode.value,
                session_track=request.session_track.value,
                modality=request.modality.value,
                topic_title=curated.title,
                topic_description=curated.description,
                cefr_band=cefr_band,
                consolidated_items=consolidated_texts,
                target_items=target_texts,
                episodic_notes=episodic_notes,
            )

        session_id = uuid4()
        noticing_batch = self._noticing_engine.extract_default_noticing_spans(
            generated.support_text
        )
        for span in noticing_batch.spans:
            await self._repository.save_noticing_span(
                NoticingSpanRecord(
                    span_id=span.span_id,
                    user_id=user_id,
                    unit_id=span.unit_id,
                    session_id=session_id,
                    surface_text=span.surface_text,
                    structural_tag=span.structural_tag,
                    presented_at=now_utc,
                    activated=False,
                )
            )

        total_i_plus_1_count = max(
            len(context_bundle.consolidated_items) + len(active_target_items),
            1,
        )
        target_ratio = round(len(active_target_items) / total_i_plus_1_count, 4)
        is_downshift = context_bundle.calibration_mode == "downshift"
        min_w, max_w = _WORD_COUNT_TARGETS[request.duration_minutes]
        if is_tab:
            cefr_scale = (
                0.35
                if cefr_band.upper() == "PRE_A1"
                else 0.45
                if cefr_band.upper() == "A1"
                else 0.70
                if cefr_band.upper() == "A2"
                else 1.0
            )
            mood_scale = (
                0.70
                if resolved_energy_mood == "low_energy" and request.duration_minutes > 5
                else 1.0
            )
            combined_scale = min(cefr_scale, mood_scale)
            if combined_scale < 1.0:
                min_w = max(20, round(min_w * combined_scale))
                max_w = max(40, round(max_w * combined_scale))
        min_s, max_s = _TURN_DURATION_TARGETS[request.duration_minutes]

        production_scenario = ProductionScenarioDTO(
            topic_category=curated.category,
            topic_title=generated.scenario_title or curated.title,
            context_brief=curated.description,
            interviewer_persona=generated.interviewer_persona or curated.persona_hint,
            opening_prompt=generated.opening_prompt,
            follow_up_prompts=generated.follow_up_prompts,
            support_text=generated.support_text,
            tts_style=generated.tts_style or curated.tts_style,
            cefr_target=cefr_band,
            noticing_annotations=noticing_batch,
            calibration_mode=context_bundle.calibration_mode,
            consolidated_count=len(context_bundle.consolidated_items),
            target_count=len(active_target_items),
            consolidated_ratio_pct=90 if is_downshift else 85,
            target_ratio_pct=10 if is_downshift else 15,
            i_plus_1_target_ratio=target_ratio,
            target_structures=[
                TargetStructureCue(
                    unit_id=item.unit.unit_id,
                    structural_tag=_warmup_structural_tag(item.unit),
                    error_category=(
                        item.unit.error_category.value
                        if item.unit.error_category is not None
                        else None
                    ),
                    salience_level=item.unit.salience_level.value,
                )
                for item in active_target_items
            ],
            word_count_target=(
                WordCountTarget(min_words=min_w, max_words=max_w)
                if request.modality == Modality.WRITING
                else None
            ),
            turn_duration_target_sec=(
                TurnDurationTargetSec(min_sec=min_s, max_sec=max_s)
                if request.modality == Modality.SPEAKING
                else None
            ),
        )

        raw_gamification = await self._repository.get_gamification(user_id)
        current_gamification = build_gamification_snapshot(
            raw_gamification,
            now_utc=now_utc,
            user_timezone=user_timezone,
            streak_grace_days=grace_days,
        )
        updated_gamification = apply_consistency_xp(
            current_gamification,
            xp_delta=XP_SESSION_START,
            now_utc=now_utc,
            user_timezone=user_timezone,
            streak_grace_days=grace_days,
        )
        await self._repository.upsert_gamification(
            user_id,
            updated_gamification.model_dump(mode="python"),
        )

        watchlist_ids = [item.unit.unit_id for item in context_bundle.watchlist_error_nodes]
        resumed_pending_ids = await self._resume_pending_cycles(user_id=user_id)
        session_doc = SessionDocument(
            session_id=session_id,
            user_id=user_id,
            status="bootstrapped",
            active_block="warmup" if warmup_items else "production",
            xp_reward_estimate=_XP_ESTIMATES[request.duration_minutes],
            xp_earned=XP_SESSION_START,
            session_mode=request.session_mode,
            session_track=request.session_track,
            modality=request.modality,
            custom_topic=request.custom_topic,
            cefr_band=cefr_band,
            topic_tags=curated.tags,
            time_allocation=time_allocation,
            warmup_items=warmup_items,
            production_scenario=production_scenario,
            watchlist_error_ids=watchlist_ids,
            gamification=updated_gamification,
            cognitive_profile=resolved_profile,
            energy_mood_state=resolved_energy_mood,
            tab_adaptations=tab_adaptations,
            session_type=request.session_type,
            rehearsal_spec=request.rehearsal_spec,
            explicit_choice_warning=" ".join(explicit_warnings) or None,
            pending_error_node_ids=resumed_pending_ids,
            energy_mood_declared=mood_declared,
            speech_nudge=speech_nudge,
            returning_after_absence=returning_after_absence,
            welcome_back_message_pt=(WELCOME_BACK_MESSAGE_PT if returning_after_absence else None),
            created_at=now_utc,
            updated_at=now_utc,
        )
        await self._repository.save_session(session_doc.model_dump(mode="json"))
        if speech_nudge is not None and speech_nudge.kind == "invite":
            await save_learner_profile(
                self._repository,
                learner_profile.model_copy(
                    update={
                        "speech_nudge": learner_profile.speech_nudge.model_copy(
                            update={
                                "last_offered_at": now_utc,
                                "last_offered_session_id": session_id,
                            }
                        )
                    }
                ),
                now_utc=now_utc,
            )
        resumed_turns: list[FeedbackTurnResponse] = []
        for err_id in resumed_pending_ids:
            unit = await self._repository.get_learning_unit(user_id=user_id, unit_id=err_id)
            if unit is None:
                continue
            projected = self._project_unit_to_feedback_turn(unit, session_doc=session_doc)
            if projected is not None:
                resumed_turns.append(projected)
        return session_doc.to_bootstrap_response(pending_error_nodes=resumed_turns)

    async def get_session(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
    ) -> SessionBootstrapResponse:
        """Retrieve a previously bootstrapped session with safe leak-free pending feedback state."""
        session_doc = await self._require_session(user_id=user_id, session_id=session_id)
        hydrated_feedback: list[FeedbackTurnResponse] = []
        for err_id in session_doc.pending_error_node_ids:
            unit = await self._repository.get_learning_unit(user_id=user_id, unit_id=err_id)
            if unit is None:
                continue
            projected = self._project_unit_to_feedback_turn(unit, session_doc=session_doc)
            if projected is not None:
                hydrated_feedback.append(projected)
        return session_doc.to_bootstrap_response(pending_error_nodes=hydrated_feedback)

    @staticmethod
    def _project_unit_to_feedback_turn(
        unit: LearningUnitDocument,
        *,
        session_doc: SessionDocument | None = None,
    ) -> FeedbackTurnResponse | None:
        state = unit.feedback_state or FeedbackState.DETECTED
        cat_enum = unit.error_category or ErrorCategory.VERB_TENSE
        cat_value = cat_enum.value
        is_tab = session_doc is not None and session_doc.cognitive_profile == "tab_support"
        cefr_band = (
            session_doc.tab_adaptations.cefr_band
            if session_doc and session_doc.tab_adaptations is not None
            else (session_doc.production_scenario.cefr_target if session_doc else unit.cefr_band)
        )
        mood_state = session_doc.energy_mood_state if session_doc else "stable"

        if state == FeedbackState.PROMPTED and unit.attempt_count == 1:
            stage1_cues = (
                filter_safe_word_bank_cues(
                    build_word_bank_cues(cat_enum, cefr_band=cefr_band),
                    unit.original_span,
                    unit.target_correction,
                )
                if is_tab
                else []
            )
            stage1_note = (
                build_tab_feedback_note_pt(
                    energy_mood_state=mood_state,
                    cefr_band=cefr_band,
                    stage="stage_1_prompt",
                )
                if is_tab
                else None
            )
            response = Stage1PromptResponse(
                error_node_id=unit.unit_id,
                hint_round=max(1, unit.hint_round),
                max_hint_rounds=max(1, unit.hint_round, get_settings().max_hint_rounds),
                original_span=unit.original_span,
                error_category=cat_value,
                hint_type=unit.last_hint_type or AllowedHintType.METALINGUISTIC_CLUE,
                hint_prompt=(
                    unit.last_hint_prompt
                    or "Check the highlighted structure and try reformulating it in your own words."
                ),
                supportive_note_pt=stage1_note,
                word_bank_cues=stage1_cues,
            )
            assert_no_target_leak_in_payload(1, response.model_dump())
            return response
        if state == FeedbackState.RECAST_SHOWN and unit.attempt_count >= 2:
            stage2_cues = build_word_bank_cues(cat_enum, cefr_band=cefr_band) if is_tab else []
            stage2_note = (
                build_tab_feedback_note_pt(
                    energy_mood_state=mood_state,
                    cefr_band=cefr_band,
                    stage="stage_2_recast",
                    is_retry=unit.attempt_count > 2,
                )
                if is_tab
                else None
            )
            return Stage2RecastResponse(
                error_node_id=unit.unit_id,
                attempt_count=unit.attempt_count,
                original_span=unit.original_span,
                error_category=cat_value,
                target_correction=unit.target_correction,
                contrastive_explanation=(
                    unit.contrastive_explanation
                    or f"Use '{unit.target_correction}' to express this naturally."
                )[:220],
                requires_original_sentence=True,
                supportive_note_pt=stage2_note,
                word_bank_cues=stage2_cues,
            )
        if state in {FeedbackState.REFORMULATION_VERIFIED, FeedbackState.RESOLVED}:
            return ReformulationVerifiedResponse(
                error_node_id=unit.unit_id,
                attempt_count=max(1, unit.attempt_count),
                self_repaired=unit.self_repaired,
                fsrs_rating_applied=2 if unit.self_repaired else 1,
            )
        return None

    async def _require_session(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
    ) -> SessionDocument:
        raw = await self._repository.get_session(user_id=user_id, session_id=session_id)
        if raw is None:
            raise ResourceNotFoundError(
                f"Session '{session_id}' was not found.",
                details={"session_id": str(session_id)},
            )
        return SessionDocument.model_validate(raw)

    async def _resolve_user_timezone(self, user_id: UUID, default_timezone: str) -> str:
        profile = await self._repository.get_user_profile(user_id)
        if profile and isinstance(profile.get("timezone"), str):
            return str(profile["timezone"])
        return default_timezone

    async def _evaluate_warmup_submission(
        self,
        unit: LearningUnitDocument,
        submission_text: str,
    ) -> bool:
        if unit.unit_type == UnitType.ERROR_NODE:
            if normalize_text(submission_text) == normalize_text(unit.original_span):
                return False
            category_name = (
                unit.error_category.value
                if unit.error_category is not None
                else ErrorCategory.VERB_TENSE.value
            )
            verification = await self._gemini_client.verify_feedback_attempt(
                original_span=unit.original_span,
                target_correction=unit.target_correction,
                error_category=category_name,
                user_attempt=submission_text,
                stage="stage_1_prompt",
            )
            return verification.target_structure_fixed and verification.meaning_coherent

        effective_tokens = [
            tok
            for tok in unit.canonical_text.split()
            if tok.lower().strip(",.;:!?") not in _CHUNK_PLACEHOLDER_WORDS
        ]
        effective_target = " ".join(effective_tokens) or unit.canonical_text
        verification = await self._gemini_client.verify_feedback_attempt(
            original_span="",
            target_correction=effective_target,
            error_category=ErrorCategory.LEXICAL_COLLOCATION.value,
            user_attempt=submission_text,
            stage="stage_1_prompt",
        )
        return (
            verification.target_structure_fixed
            and verification.meaning_coherent
            and len(tokenize_normalized(submission_text)) >= 4
        )

    async def submit_warmup_item(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        unit_id: UUID,
        request: WarmupSubmitRequest,
        default_timezone: str = "America/Sao_Paulo",
    ) -> WarmupEvaluationResponse:
        """Evaluate a Block 1 CR warmup item, updating FSRS or dispatching Stage 1 prompt."""
        now_utc = self._clock.now_utc()
        session_doc = await self._require_session(user_id=user_id, session_id=session_id)
        unit = await self._repository.get_learning_unit(user_id=user_id, unit_id=unit_id)
        if unit is None:
            raise ResourceNotFoundError(
                f"Learning unit '{unit_id}' was not found.",
                details={"unit_id": str(unit_id)},
            )

        user_timezone = await self._resolve_user_timezone(user_id, default_timezone)
        is_correct = await self._evaluate_warmup_submission(unit, request.submission_text)
        warmup_total_count = len(session_doc.warmup_items)
        grace_days = _streak_grace_days(session_doc.cognitive_profile)
        ignore_latency = session_doc.cognitive_profile == "tab_support"

        raw_gamification = await self._repository.get_gamification(user_id)
        current_gamification = build_gamification_snapshot(
            raw_gamification,
            now_utc=now_utc,
            user_timezone=user_timezone,
            streak_grace_days=grace_days,
        )

        if is_correct:
            signals = PerformanceSignals(
                task_measure_type=TaskMeasureType.CR,
                modality=request.modality.value,
                produced_correctly_first_try=True,
                attempt_count=1,
                recast_shown=False,
                self_repaired_on_prompt=False,
                hint_used=request.hint_used,
                used_in_novel_context=False,
                response_latency_ms=request.response_latency_ms,
                hesitation_ratio=request.hesitation_ratio,
                edit_backtrack_count=request.edit_backtrack_count,
                ignore_latency_penalties=ignore_latency,
            )
            computed_rating = compute_fsrs_rating(signals)
            if computed_rating == Rating.Easy:
                computed_rating = Rating.Good

            fsrs_result = await self._fsrs_service.record_review(
                user_id=user_id,
                unit_id=unit.unit_id,
                card_state=unit.fsrs,
                signals=signals,
                user_timezone=user_timezone,
                rating_override=computed_rating,
                salience_level=unit.salience_level.value,
                unit_state=unit.to_memory_unit_state(),
            )
            if fsrs_result.is_canonical_daily_review:
                clean_reviews = (
                    unit.consecutive_clean_reviews + 1
                    if fsrs_result.rating_applied in (3, 4)
                    else 0
                )
                updated_unit = unit.model_copy(
                    update={
                        "fsrs": fsrs_result.card_state,
                        "memory_stage": fsrs_result.memory_stage,
                        "consecutive_clean_reviews": clean_reviews,
                        "last_used_at": now_utc,
                        "updated_at": now_utc,
                    }
                )
            else:
                updated_unit = unit.model_copy(
                    update={"last_used_at": now_utc, "updated_at": now_utc}
                )
            await self._repository.update_learning_unit(updated_unit)

            completed_ids = list(session_doc.completed_warmup_ids)
            if unit_id not in completed_ids:
                completed_ids.append(unit_id)

            if fsrs_result.rating_applied == 3:
                xp_awarded = XP_WARMUP_GOOD
            elif fsrs_result.rating_applied == 2:
                xp_awarded = XP_WARMUP_HARD
            else:
                xp_awarded = 0
            updated_gamification = apply_consistency_xp(
                current_gamification,
                xp_delta=xp_awarded,
                now_utc=now_utc,
                user_timezone=user_timezone,
                streak_grace_days=grace_days,
            )
            await self._repository.upsert_gamification(
                user_id,
                updated_gamification.model_dump(mode="python"),
            )

            warmup_completed_count = len(completed_ids)
            block_completed = warmup_completed_count >= warmup_total_count
            next_block: Literal["warmup", "production", "feedback"] = (
                "production" if block_completed else "warmup"
            )
            migrated_ids = list(session_doc.migrated_unit_ids_today)
            if (
                unit.memory_stage == MemoryStage.DECLARATIVE
                and fsrs_result.memory_stage == MemoryStage.PROCEDURAL
                and unit_id not in migrated_ids
            ):
                migrated_ids.append(unit_id)

            updated_session = session_doc.model_copy(
                update={
                    "status": "in_progress",
                    "active_block": next_block,
                    "completed_warmup_ids": completed_ids,
                    "migrated_unit_ids_today": migrated_ids,
                    "xp_earned": session_doc.xp_earned + xp_awarded,
                    "gamification": updated_gamification,
                    "updated_at": now_utc,
                }
            )
            await self._repository.save_session(updated_session.model_dump(mode="json"))

            rating_literal = cast(Literal[1, 2, 3], min(3, max(1, fsrs_result.rating_applied)))
            return WarmupEvaluationResponse(
                session_id=session_id,
                unit_id=unit_id,
                is_correct=True,
                fsrs_rating_applied=rating_literal,
                is_canonical_daily_review=fsrs_result.is_canonical_daily_review,
                new_stability_days=round(fsrs_result.card_state.stability, 2),
                new_memory_stage=fsrs_result.memory_stage,
                xp_awarded=xp_awarded,
                feedback_turn=None,
                warmup_completed_count=warmup_completed_count,
                warmup_total_count=warmup_total_count,
                block_completed=block_completed,
                next_block=next_block,
                gamification=updated_gamification,
            )

        # Incorrect warmup attempt -> prepare ErrorNode for Stage 1 (or gentle recast if low_energy)
        if unit.unit_type == UnitType.ERROR_NODE:
            if unit.feedback_state != FeedbackState.DETECTED or unit.attempt_count != 0:
                reset_unit = unit.model_copy(
                    update={
                        "feedback_state": FeedbackState.DETECTED,
                        "attempt_count": 0,
                        "hint_round": 0,
                        "recast_shown": False,
                        "noticed": True,
                        "updated_at": now_utc,
                    }
                )
                await self._repository.update_learning_unit(reset_unit)
            target_error_id = unit.unit_id
            target_error_category = unit.error_category or ErrorCategory.VERB_TENSE
        else:
            target_frame = unit.syntactic_frame or unit.canonical_text
            raw_emb_text = (
                f"[{ErrorCategory.LEXICAL_COLLOCATION.value}] "
                f"gap: {request.submission_text} | target: {target_frame} "
                f"| anchor: {unit.canonical_text}"
            )
            emb_text = _truncate_words(raw_emb_text, 120)
            embedding = (await self._embedding_provider.embed_texts([emb_text]))[0]
            initial_d0 = FSRSSchedulerService.compute_initial_difficulty(
                salience_level=unit.salience_level.value
            )
            chunk_expl = (
                f"Incorporate '{unit.canonical_text}' naturally to convey the intended meaning."
            )
            chunk_error_node = LearningUnitDocument(
                user_id=user_id,
                unit_type=UnitType.ERROR_NODE,
                cefr_band=session_doc.cefr_band,
                origin_mode=session_doc.session_mode.value,
                canonical_text=unit.canonical_text,
                original_span=request.submission_text,
                target_correction=unit.canonical_text,
                abstract_rule=target_frame,
                contrastive_explanation=chunk_expl[:220],
                error_category=ErrorCategory.LEXICAL_COLLOCATION,
                salience_level=unit.salience_level,
                noticed=True,
                feedback_state=FeedbackState.DETECTED,
                attempt_count=0,
                occurrence_count=1,
                context_examples=[request.submission_text],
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
            saved_chunk_err = await self._repository.upsert_learning_unit(chunk_error_node)
            target_error_id = saved_chunk_err.unit_id
            target_error_category = ErrorCategory.LEXICAL_COLLOCATION

        feedback_turn = await self._dispatch_session_feedback(
            session_doc=session_doc,
            user_id=user_id,
            error_node_id=target_error_id,
            error_category=target_error_category,
            modality=request.modality.value,
        )
        assert_no_target_leak_in_payload(feedback_turn.attempt_count, feedback_turn.model_dump())

        pending_ids = list(session_doc.pending_error_node_ids)
        if feedback_turn.error_node_id not in pending_ids:
            pending_ids.append(feedback_turn.error_node_id)

        warmup_completed_count = len(session_doc.completed_warmup_ids)
        block_completed = warmup_completed_count >= warmup_total_count and warmup_total_count > 0
        next_block_fail: Literal["warmup", "production", "feedback"] = (
            "production" if block_completed else "warmup"
        )
        updated_session = session_doc.model_copy(
            update={
                "status": "in_progress",
                "pending_error_node_ids": pending_ids,
                "gamification": current_gamification,
                "updated_at": now_utc,
            }
        )
        await self._repository.save_session(updated_session.model_dump(mode="json"))

        return WarmupEvaluationResponse(
            session_id=session_id,
            unit_id=unit_id,
            is_correct=False,
            fsrs_rating_applied=None,
            is_canonical_daily_review=None,
            new_stability_days=None,
            new_memory_stage=None,
            xp_awarded=0,
            feedback_turn=feedback_turn,
            warmup_completed_count=warmup_completed_count,
            warmup_total_count=warmup_total_count,
            block_completed=block_completed,
            next_block=next_block_fail,
            gamification=current_gamification,
        )

    def _build_turn_noticing_batch(
        self,
        *,
        transcript: str,
        dispatched_errors: list[DispatchedErrorPair],
        valid_chunks: list[tuple[str, str]],
    ) -> NoticingAnnotationBatch:
        """Assemble L2-only Noticing spans combining error gaps, reduced forms, and chunks."""
        candidates: list[NoticingSpan] = []
        error_gap_span_ids: set[UUID] = set()
        occupied_ranges: list[tuple[int, int]] = []

        for stage1_resp, salience in dispatched_errors:
            span_text = stage1_resp.original_span.strip()
            if not span_text:
                continue
            match = re.search(re.escape(span_text), transcript, flags=re.IGNORECASE)
            if match is None or match.end() <= match.start():
                continue
            if _overlaps_any(match.start(), match.end(), occupied_ranges):
                continue
            span = NoticingSpan(
                unit_id=stage1_resp.error_node_id,
                start_char=match.start(),
                end_char=match.end(),
                surface_text=match.group(0),
                salience_level=salience,
                highlight_style=HighlightStyle.HIGHLIGHT_AMBER_GAP,
                structural_tag=f"[{stage1_resp.error_category}]",
                contrastive_l2_pair=None,
                requires_noticing_check=True,
            )
            candidates.append(span)
            error_gap_span_ids.add(span.span_id)
            occupied_ranges.append((match.start(), match.end()))

        for pattern, salience, tag, contrastive in _REDUCED_FORM_PATTERNS:
            for match in re.finditer(pattern, transcript, flags=re.IGNORECASE):
                if match.end() <= match.start():
                    continue
                if _overlaps_any(match.start(), match.end(), occupied_ranges):
                    continue
                candidates.append(
                    NoticingSpan(
                        start_char=match.start(),
                        end_char=match.end(),
                        surface_text=match.group(0),
                        salience_level=salience,
                        highlight_style=resolve_highlight_style(salience),
                        structural_tag=tag,
                        contrastive_l2_pair=contrastive,
                        requires_noticing_check=True,
                    )
                )
                occupied_ranges.append((match.start(), match.end()))
                break

        for canonical_text, syntactic_frame in valid_chunks:
            match = re.search(re.escape(canonical_text), transcript, flags=re.IGNORECASE)
            if match is None or match.end() <= match.start():
                continue
            if _overlaps_any(match.start(), match.end(), occupied_ranges):
                continue
            tag_body = (syntactic_frame or canonical_text)[:60]
            candidates.append(
                NoticingSpan(
                    start_char=match.start(),
                    end_char=match.end(),
                    surface_text=match.group(0),
                    salience_level=SalienceLevel.SALIENT,
                    highlight_style=HighlightStyle.PILL_OUTLINE_STRUCTURAL,
                    structural_tag=f"[{tag_body}]",
                    contrastive_l2_pair=None,
                    requires_noticing_check=True,
                )
            )
            occupied_ranges.append((match.start(), match.end()))

        return self._noticing_engine.build_annotation_batch(
            transcript,
            candidates,
            error_gap_span_ids=error_gap_span_ids,
        )

    async def submit_production_turn(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        modality: Modality,
        text_input: str | None = None,
        audio_bytes: bytes | None = None,
        audio_mime_type: str | None = None,
        audio_duration_sec: float = 0.0,
        response_latency_ms: int = 0,
        edit_backtrack_count: int = 0,
        default_timezone: str = "America/Sao_Paulo",
    ) -> ProductionTurnResponse:
        """Analyze a Block 2 speaking/writing turn with anti-pollution and Stage 1 guardrails."""
        now_utc = self._clock.now_utc()
        session_doc = await self._require_session(user_id=user_id, session_id=session_id)
        user_timezone = await self._resolve_user_timezone(user_id, default_timezone)

        watchlist_descriptions: list[str] = []
        watchlist_categories: set[ErrorCategory] = set()
        for err_id in session_doc.watchlist_error_ids:
            watch_unit = await self._repository.get_learning_unit(user_id=user_id, unit_id=err_id)
            if watch_unit is not None and watch_unit.error_category is not None:
                watchlist_categories.add(watch_unit.error_category)
                watchlist_descriptions.append(
                    f"[{watch_unit.error_category.value}] {watch_unit.original_span} "
                    f"-> {watch_unit.target_correction}"
                )

        tab_context = (
            build_tab_prompt_context(session_doc.tab_adaptations)
            or TabPromptContext(enabled=True, energy_mood_state=session_doc.energy_mood_state)
            if session_doc.cognitive_profile == "tab_support"
            else None
        )
        turn_learner_profile = await load_learner_profile(self._repository, user_id)
        active_goal = turn_learner_profile.personal_goal
        goal_kwargs: dict[str, str] = (
            {"personal_goal": active_goal.description}
            if active_goal is not None and active_goal.status == "active"
            else {}
        )
        if tab_context is not None:
            analysis = await self._gemini_client.analyze_production(
                **goal_kwargs,
                modality=modality.value,
                session_mode=session_doc.session_mode.value,
                session_track=session_doc.session_track.value,
                topic_title=session_doc.production_scenario.topic_title,
                cefr_band=session_doc.cefr_band,
                watchlist_errors=watchlist_descriptions,
                text_input=text_input,
                audio_bytes=audio_bytes,
                audio_mime_type=audio_mime_type,
                tab_context=tab_context,
            )
        else:
            analysis = await self._gemini_client.analyze_production(
                **goal_kwargs,
                modality=modality.value,
                session_mode=session_doc.session_mode.value,
                session_track=session_doc.session_track.value,
                topic_title=session_doc.production_scenario.topic_title,
                cefr_band=session_doc.cefr_band,
                watchlist_errors=watchlist_descriptions,
                text_input=text_input,
                audio_bytes=audio_bytes,
                audio_mime_type=audio_mime_type,
            )

        if analysis.goal_achievement_mention and goal_kwargs:
            # v2 (p24): ask the learner on the next screen; the status never changes here.
            await save_learner_profile(
                self._repository,
                turn_learner_profile.model_copy(
                    update={
                        "goal_achievement_flagged_at": now_utc,
                        "goal_check_snoozed_until": None,
                    }
                ),
                now_utc=now_utc,
            )

        # Raw transcript is strictly segregated outside vector collections.
        await self._repository.save_raw_transcript(
            user_id=user_id,
            session_id=session_id,
            raw_transcript=analysis.transcript,
            created_at=now_utc,
        )

        filtered_items: list[GeminiDetectedErrorItem] = []
        seen_keys: set[tuple[ErrorCategory, str]] = set()
        for err in analysis.detected_errors:
            orig_clean = err.original_span.strip()
            target_clean = err.target_correction.strip()
            if not orig_clean or not target_clean:
                continue
            norm_orig = normalize_text(orig_clean)
            if not norm_orig or norm_orig == normalize_text(target_clean):
                continue
            if err.online_self_corrected:
                continue
            if err.asr_confidence < MIN_ASR_CONFIDENCE:
                continue
            if err.severity == "stylistic":
                continue
            if _is_filler_only(orig_clean):
                continue
            if is_mechanical_qwerty_typo(orig_clean, target_clean):
                continue
            dedup_key = (err.error_category, norm_orig)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            filtered_items.append(err)

        evaluated_candidates: list[_EvaluatedErrorCandidate] = []
        if filtered_items:
            emb_texts = [_build_error_embedding_text(item) for item in filtered_items]
            vectors = await self._embedding_provider.embed_texts(emb_texts)
            for item, emb_text, vector in zip(filtered_items, emb_texts, vectors, strict=True):
                existing = await self._repository.find_similar_learning_unit(
                    user_id=user_id,
                    unit_type=UnitType.ERROR_NODE,
                    query_embedding=vector,
                    min_cosine=ERROR_DEDUP_MIN_COSINE,
                    error_category=item.error_category,
                )
                is_recurring = existing is not None or item.error_category in watchlist_categories
                evaluated_candidates.append(
                    _EvaluatedErrorCandidate(
                        item=item,
                        embedding_text=emb_text,
                        embedding=vector,
                        is_recurring=is_recurring,
                    )
                )

        evaluated_candidates.sort(
            key=lambda cand: (
                0 if cand.item.severity == "global" else 1,
                0 if cand.is_recurring else 1,
                0 if cand.item.severity == "morphosyntactic" else 1,
                cand.item.error_category.value,
                cand.item.original_span.lower(),
            )
        )
        selected_candidates = evaluated_candidates[:MAX_ERROR_NODES_PER_SESSION]
        # v2 (p15, p23): errors above the session cap are kept as pending occurrences
        # (no FSRS card) and enter on later days by priority — never discarded.
        for overflow in evaluated_candidates[MAX_ERROR_NODES_PER_SESSION:]:
            await self._repository.save_pending_occurrence(
                PendingOccurrenceRecord(
                    user_id=user_id,
                    candidate=IngestionCandidateError(
                        original_span=overflow.item.original_span.strip(),
                        target_correction=overflow.item.target_correction.strip(),
                        error_category=overflow.item.error_category,
                        normalized_pattern=overflow.item.normalized_pattern,
                        abstract_rule=overflow.item.abstract_rule,
                        contrastive_explanation=overflow.item.contrastive_explanation,
                        context_example=overflow.item.original_span.strip(),
                        severity=overflow.item.severity,
                        is_recurring=overflow.is_recurring,
                        asr_confidence=overflow.item.asr_confidence,
                        salience_level=overflow.item.salience_level,
                    ),
                    user_cefr_band=session_doc.cefr_band,
                    origin_mode=session_doc.session_mode.value,
                    created_at=now_utc,
                )
            )

        dispatched_errors: list[DispatchedErrorPair] = []
        deferred_ids: list[UUID] = list(session_doc.deferred_error_node_ids)
        for candidate in selected_candidates:
            item = candidate.item
            duplicate = await self._repository.find_similar_learning_unit(
                user_id=user_id,
                unit_type=UnitType.ERROR_NODE,
                query_embedding=candidate.embedding,
                min_cosine=ERROR_DEDUP_MIN_COSINE,
                error_category=item.error_category,
            )
            if duplicate is not None:
                existing_unit, _sim = duplicate
                examples = [*existing_unit.context_examples, item.original_span.strip()][
                    -MAX_CONTEXT_EXAMPLES_FIFO:
                ]
                merged_stage = (
                    MemoryStage.DECLARATIVE
                    if existing_unit.memory_stage == MemoryStage.PROCEDURAL
                    else existing_unit.memory_stage
                )
                explanation = (
                    item.contrastive_explanation.strip() or existing_unit.contrastive_explanation
                )[:220]
                merged_unit = existing_unit.model_copy(
                    update={
                        "original_span": item.original_span.strip(),
                        "target_correction": item.target_correction.strip(),
                        "contrastive_explanation": explanation,
                        "occurrence_count": existing_unit.occurrence_count + 1,
                        "context_examples": examples,
                        "noticed": True,
                        "feedback_state": FeedbackState.DETECTED,
                        "attempt_count": 0,
                        "hint_round": 0,
                        "recast_shown": False,
                        "memory_stage": merged_stage,
                        # v2: a recurrence also reopens units that left review (target_reached).
                        "fsrs": existing_unit.fsrs.model_copy(update={"target_reached": False}),
                        "updated_at": now_utc,
                    }
                )
                saved_unit = await self._repository.update_learning_unit(merged_unit)
            else:
                initial_d0 = FSRSSchedulerService.compute_initial_difficulty(
                    salience_level=item.salience_level.value
                )
                cat_label = item.error_category.value.replace("_", " ")
                raw_expl = (
                    item.contrastive_explanation.strip()
                    or f"Adjust the {cat_label} structure to sound natural in English."
                )
                new_error = LearningUnitDocument(
                    user_id=user_id,
                    unit_type=UnitType.ERROR_NODE,
                    cefr_band=session_doc.cefr_band,
                    origin_mode=session_doc.session_mode.value,
                    canonical_text=item.normalized_pattern.strip() or item.original_span.strip(),
                    original_span=item.original_span.strip(),
                    target_correction=item.target_correction.strip(),
                    abstract_rule=item.abstract_rule.strip() or item.error_category.value,
                    contrastive_explanation=raw_expl[:220],
                    error_category=item.error_category,
                    salience_level=item.salience_level,
                    noticed=True,
                    feedback_state=FeedbackState.DETECTED,
                    attempt_count=0,
                    occurrence_count=1,
                    context_examples=[item.original_span.strip()],
                    memory_stage=MemoryStage.DECLARATIVE,
                    fsrs=FSRSCardState(
                        due_at=now_utc,
                        stability=0.0,
                        difficulty=initial_d0,
                        fsrs_state=0,
                    ),
                    embedding_text=candidate.embedding_text,
                    embedding=candidate.embedding,
                    created_at=now_utc,
                    updated_at=now_utc,
                )
                saved_unit = await self._repository.upsert_learning_unit(new_error)

            if session_doc.session_type == SessionType.PRESSURE_REHEARSAL:
                # v2 (p22): no correction during the rehearsal; the error waits in
                # `detected` and its hint cycle starts when the rehearsal ends.
                if saved_unit.unit_id not in deferred_ids:
                    deferred_ids.append(saved_unit.unit_id)
                continue
            feedback_resp = await self._dispatch_session_feedback(
                session_doc=session_doc,
                user_id=user_id,
                error_node_id=saved_unit.unit_id,
                error_category=saved_unit.error_category or ErrorCategory.VERB_TENSE,
                modality=modality.value,
            )
            assert_no_target_leak_in_payload(
                feedback_resp.attempt_count, feedback_resp.model_dump()
            )
            dispatched_errors.append((feedback_resp, saved_unit.salience_level))

        valid_chunks: list[tuple[str, str]] = []
        chunk_candidates: list[IngestionCandidateChunk] = list(session_doc.detected_chunks_buffer)
        seen_chunk_keys: set[str] = {c.canonical_text.strip().lower() for c in chunk_candidates}
        for chunk in analysis.detected_chunks:
            chunk_tokens = count_tokens(chunk.canonical_text)
            anchor_tokens = count_tokens(chunk.user_anchor_sentence)
            if 2 <= chunk_tokens <= 12 and anchor_tokens >= 6:
                cleaned_chunk = chunk.canonical_text.strip()
                cleaned_frame = chunk.syntactic_frame.strip()
                valid_chunks.append((cleaned_chunk, cleaned_frame))
                if cleaned_chunk.lower() not in seen_chunk_keys:
                    seen_chunk_keys.add(cleaned_chunk.lower())
                    chunk_candidates.append(
                        IngestionCandidateChunk(
                            canonical_text=cleaned_chunk,
                            syntactic_frame=cleaned_frame,
                            user_anchor_sentence=chunk.user_anchor_sentence.strip(),
                            cefr_band=chunk.cefr_band,
                            noticed=True,
                            used_without_recast=True,
                            salience_level=SalienceLevel.SALIENT,
                        )
                    )

        noticing_batch = self._build_turn_noticing_batch(
            transcript=analysis.transcript,
            dispatched_errors=dispatched_errors,
            valid_chunks=valid_chunks,
        )
        for span in noticing_batch.spans:
            await self._repository.save_noticing_span(
                NoticingSpanRecord(
                    span_id=span.span_id,
                    user_id=user_id,
                    unit_id=span.unit_id,
                    session_id=session_id,
                    surface_text=span.surface_text,
                    structural_tag=span.structural_tag,
                    presented_at=now_utc,
                    activated=True,
                )
            )

        turn_word_count = count_tokens(analysis.transcript)
        new_turn_count = session_doc.turn_count + 1
        new_word_count = session_doc.word_count + turn_word_count
        added_seconds = (
            audio_duration_sec
            if modality == Modality.SPEAKING
            else max(0.0, response_latency_ms / 1000.0)
        )
        new_active_seconds = round(session_doc.active_production_seconds + added_seconds, 2)

        pending_error_nodes = [resp for resp, _sal in dispatched_errors]
        pending_ids = list(session_doc.pending_error_node_ids)
        for err_resp in pending_error_nodes:
            if err_resp.error_node_id not in pending_ids:
                pending_ids.append(err_resp.error_node_id)

        # v2 (p11, p15): no minimum volume — any practice can move on to feedback/closing.
        ready_for_feedback = True

        grace_days = _streak_grace_days(session_doc.cognitive_profile)
        raw_gamification = await self._repository.get_gamification(user_id)
        current_gamification = build_gamification_snapshot(
            raw_gamification,
            now_utc=now_utc,
            user_timezone=user_timezone,
            streak_grace_days=grace_days,
        )
        updated_gamification = apply_consistency_xp(
            current_gamification,
            xp_delta=XP_PRODUCTION_TURN,
            now_utc=now_utc,
            user_timezone=user_timezone,
            streak_grace_days=grace_days,
        )
        await self._repository.upsert_gamification(
            user_id,
            updated_gamification.model_dump(mode="python"),
        )

        new_hesitations = [*session_doc.recorded_hesitation_ratios, analysis.hesitation_ratio]
        new_speech_rates = list(session_doc.recorded_speech_rates_wpm)
        if analysis.speech_rate_wpm is not None:
            new_speech_rates.append(analysis.speech_rate_wpm)

        updated_session = session_doc.model_copy(
            update={
                "status": "in_progress",
                "active_block": "production",
                "turn_count": new_turn_count,
                "active_production_seconds": new_active_seconds,
                "word_count": new_word_count,
                "recorded_hesitation_ratios": new_hesitations,
                "recorded_speech_rates_wpm": new_speech_rates,
                "recorded_backtracks": session_doc.recorded_backtracks + edit_backtrack_count,
                "detected_chunks_buffer": chunk_candidates,
                "pending_error_node_ids": pending_ids,
                "deferred_error_node_ids": deferred_ids,
                "xp_earned": session_doc.xp_earned + XP_PRODUCTION_TURN,
                "gamification": updated_gamification,
                "updated_at": now_utc,
            }
        )
        await self._repository.save_session(updated_session.model_dump(mode="json"))

        fluency_metrics = FluencyMetricsDTO(
            asr_confidence=analysis.asr_confidence,
            hesitation_ratio=analysis.hesitation_ratio,
            response_latency_ms=response_latency_ms,
            edit_backtrack_count=edit_backtrack_count,
            speech_rate_wpm=analysis.speech_rate_wpm,
            fluency_summary=analysis.fluency_summary,
        )

        return ProductionTurnResponse(
            session_id=session_id,
            turn_id=uuid4(),
            turn_number=new_turn_count,
            modality=modality,
            transcript=analysis.transcript,
            word_count=turn_word_count,
            fluency_metrics=fluency_metrics,
            interlocutor_followup=analysis.interlocutor_followup,
            noticing_annotations=noticing_batch,
            pending_error_nodes=pending_error_nodes,
            chunks_noticed_count=len(valid_chunks),
            xp_awarded=XP_PRODUCTION_TURN,
            ready_for_feedback_block=ready_for_feedback,
            gamification=updated_gamification,
        )

    async def finish_rehearsal(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
    ) -> SessionBootstrapResponse:
        """End the Pressure Rehearsal simulation and start the post-rehearsal hint cycles.

        v2 (p22): errors collected during the simulation (deferred, still `detected`) are
        dispatched now — hint first, like any other correction.
        """
        session_doc = await self._require_session(user_id=user_id, session_id=session_id)
        if session_doc.session_type != SessionType.PRESSURE_REHEARSAL:
            raise InvalidStateTransitionError(
                "Only a pressure_rehearsal session has a rehearsal to finish.",
                details={"session_id": str(session_id)},
            )
        pending_ids = list(session_doc.pending_error_node_ids)
        for err_id in session_doc.deferred_error_node_ids:
            unit = await self._repository.get_learning_unit(user_id=user_id, unit_id=err_id)
            if unit is None or unit.feedback_state != FeedbackState.DETECTED:
                continue
            await self._dispatch_session_feedback(
                session_doc=session_doc,
                user_id=user_id,
                error_node_id=err_id,
                error_category=unit.error_category or ErrorCategory.VERB_TENSE,
                modality=session_doc.modality.value,
            )
            if err_id not in pending_ids:
                pending_ids.append(err_id)
        updated = session_doc.model_copy(
            update={
                "active_block": "feedback",
                "pending_error_node_ids": pending_ids,
                "deferred_error_node_ids": [],
                "updated_at": self._clock.now_utc(),
            }
        )
        await self._repository.save_session(updated.model_dump(mode="json"))
        return await self.get_session(user_id=user_id, session_id=session_id)

    async def synthesize_interlocutor_tts(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        request: TtsSynthesizeRequest,
    ) -> bytes:
        """Validate session existence and synthesize persona-calibrated WAV audio."""
        await self._require_session(user_id=user_id, session_id=session_id)
        voice, style = _TTS_PERSONA_CONFIG[request.persona]
        return await self._gemini_client.synthesize_tts(
            text=request.text,
            style=style,
            voice=voice,
        )

    async def complete_session(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        request: CompleteSessionRequest,
        default_timezone: str = "America/Sao_Paulo",
    ) -> DailyDiagnosticSummaryResponse:
        """Run AtomicIngestionPipeline, finalize XP/streak, and build daily diagnostic summary."""
        now_utc = self._clock.now_utc()
        session_doc = await self._require_session(user_id=user_id, session_id=session_id)
        if session_doc.diagnostic_summary is not None and session_doc.status in {
            "completed",
            "abandoned",
        }:
            return session_doc.diagnostic_summary

        user_timezone = await self._resolve_user_timezone(user_id, default_timezone)
        session_errors: list[LearningUnitDocument] = []
        for err_id in session_doc.pending_error_node_ids:
            err_unit = await self._repository.get_learning_unit(user_id=user_id, unit_id=err_id)
            if err_unit is not None:
                session_errors.append(err_unit)

        pre_recorded_categories: list[str] = []
        for err_unit in session_errors:
            if err_unit.error_category is not None:
                cat_val = err_unit.error_category.value
                if cat_val not in pre_recorded_categories:
                    pre_recorded_categories.append(cat_val)

        avg_hesitation = (
            round(
                sum(session_doc.recorded_hesitation_ratios)
                / len(session_doc.recorded_hesitation_ratios),
                4,
            )
            if session_doc.recorded_hesitation_ratios
            else 0.0
        )
        avg_wpm = (
            round(
                sum(session_doc.recorded_speech_rates_wpm)
                / len(session_doc.recorded_speech_rates_wpm),
                1,
            )
            if session_doc.recorded_speech_rates_wpm
            else 0.0
        )

        is_tab_session = session_doc.cognitive_profile == "tab_support"
        tab_daily_cap = (
            session_doc.tab_adaptations.max_new_units_today
            if (is_tab_session and session_doc.tab_adaptations is not None)
            else (4 if is_tab_session else None)
        )
        end_payload = SessionEndPayload(
            session_id=session_id,
            user_id=user_id,
            modality=session_doc.modality.value,
            session_mode=session_doc.session_mode.value,
            session_track=session_doc.session_track.value,
            topic_tags=list(session_doc.topic_tags),
            audio_duration_sec=(
                session_doc.active_production_seconds
                if session_doc.modality == Modality.SPEAKING
                else 0.0
            ),
            word_count=session_doc.word_count,
            user_cefr_band=session_doc.cefr_band,
            user_timezone=user_timezone,
            candidate_errors=[],
            candidate_chunks=list(session_doc.detected_chunks_buffer),
            pre_recorded_error_categories=pre_recorded_categories,
            fluency_metrics={
                "avg_hesitation_ratio": avg_hesitation,
                "avg_speech_rate_wpm": avg_wpm,
                "active_production_seconds": session_doc.active_production_seconds,
                "word_count": float(session_doc.word_count),
                "backtrack_count": float(session_doc.recorded_backtracks),
            },
            max_new_units_per_day=tab_daily_cap,
        )
        ingestion_report = await self._ingestion_pipeline.ingest_session(end_payload)
        # v2 (p11): leaving before the estimated time is not abandonment; what was practiced
        # counts. `force_early_exit` is accepted for compatibility but no longer penalizes.
        _ = request.force_early_exit
        final_status: Literal["completed", "abandoned"] = "completed"

        # (a) Structures that migrated to stable procedural memory today
        all_units = await self._repository.list_learning_units(user_id)
        migrated_ids_set = set(session_doc.migrated_unit_ids_today)
        migrated_units: list[MigratedUnitDTO] = []
        for unit in all_units:
            if unit.memory_stage != MemoryStage.PROCEDURAL:
                continue
            updated_during_session = unit.updated_at >= session_doc.created_at
            if unit.unit_id in migrated_ids_set or updated_during_session:
                migrated_units.append(
                    MigratedUnitDTO(
                        unit_id=unit.unit_id,
                        unit_type=unit.unit_type.value,
                        canonical_text=unit.canonical_text,
                        stability_days=round(unit.fsrs.stability, 2),
                        lapses=unit.fsrs.lapses,
                    )
                )

        # (b) Exact 1..3 improvement points (grammar, collocation, or fluency/hesitation)
        improvement_points = self._build_improvement_points(
            session_doc=session_doc,
            session_errors=session_errors,
            avg_hesitation=avg_hesitation,
            avg_wpm=avg_wpm,
        )

        # (c) Tomorrow's FSRS review plan
        tomorrows_plan = self._build_tomorrows_fsrs_plan(all_units=all_units, now_utc=now_utc)

        # Consistency XP for verified self-repairs and full completion
        self_repaired_count = sum(
            1
            for err in session_errors
            if err.feedback_state in {FeedbackState.REFORMULATION_VERIFIED, FeedbackState.RESOLVED}
            and err.self_repaired
        )
        completion_xp_delta = self_repaired_count * XP_SELF_REPAIR
        if final_status == "completed":
            completion_xp_delta += XP_SESSION_COMPLETE

        grace_days = _streak_grace_days(session_doc.cognitive_profile)
        raw_gamification = await self._repository.get_gamification(user_id)
        current_gamification = build_gamification_snapshot(
            raw_gamification,
            now_utc=now_utc,
            user_timezone=user_timezone,
            streak_grace_days=grace_days,
        )
        updated_gamification = apply_consistency_xp(
            current_gamification,
            xp_delta=completion_xp_delta,
            now_utc=now_utc,
            user_timezone=user_timezone,
            streak_grace_days=grace_days,
        )
        if completion_xp_delta > 0:
            await self._repository.upsert_gamification(
                user_id,
                updated_gamification.model_dump(mode="python"),
            )

        total_session_xp = session_doc.xp_earned + completion_xp_delta
        summary = DailyDiagnosticSummaryResponse(
            session_id=session_id,
            status=final_status,
            duration_minutes=session_doc.time_allocation.duration_minutes,
            session_mode=session_doc.session_mode,
            session_track=session_doc.session_track,
            modality=session_doc.modality,
            active_production_seconds=session_doc.active_production_seconds,
            word_count=session_doc.word_count,
            xp_earned_session=total_session_xp,
            migrated_to_procedural=migrated_units,
            top_improvement_points=improvement_points,
            tomorrows_fsrs_plan=tomorrows_plan,
            gamification=updated_gamification,
            ingestion_report=ingestion_report,
            completed_at=now_utc,
        )

        await self._enrich_daily_summary(
            user_id=user_id,
            now_utc=now_utc,
            user_timezone=user_timezone,
            migrated_units=migrated_units,
            improvement_points=improvement_points,
            tomorrows_plan=tomorrows_plan,
        )

        updated_session = session_doc.model_copy(
            update={
                "status": final_status,
                "active_block": "feedback",
                "xp_earned": total_session_xp,
                "diagnostic_summary": summary,
                "gamification": updated_gamification,
                "completed_at": now_utc,
                "updated_at": now_utc,
            }
        )
        await self._repository.save_session(updated_session.model_dump(mode="json"))
        return summary

    async def _enrich_daily_summary(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        user_timezone: str,
        migrated_units: list[MigratedUnitDTO],
        improvement_points: list[ImprovementPointDTO],
        tomorrows_plan: TomorrowsFsrsPlanDTO,
    ) -> None:
        """Fold what became stable, 1–3 improvement points and tomorrow's plan into the
        single daily EpisodicSummary (v2, p28). Never includes target_correction of errors
        still in hint rounds: improvement points are already leak-guarded upstream.
        """
        local_date = local_date_str(now_utc, user_timezone)
        daily = await self._repository.get_episodic_summary_for_date(
            user_id=user_id, local_date=local_date
        )
        if daily is None:
            return
        stable_today = list(daily.stable_today)
        for unit in migrated_units:
            if unit.canonical_text not in stable_today:
                stable_today.append(unit.canonical_text)
        points = [point.title for point in improvement_points][:3]
        plan = (
            f"{tomorrows_plan.due_tomorrow_count} revisões "
            f"(~{max(1, round(tomorrows_plan.estimated_duration_seconds / 60))} min)"
            if tomorrows_plan.due_tomorrow_count
            else "Sem revisões marcadas para amanhã"
        )
        await self._repository.upsert_episodic_summary(
            daily.model_copy(
                update={
                    "stable_today": stable_today,
                    "improvement_points": points,
                    "tomorrow_review_plan": plan,
                    "updated_at": now_utc,
                }
            )
        )

    async def get_session_summary(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
    ) -> DailyDiagnosticSummaryResponse:
        """Retrieve persisted DailyDiagnosticSummaryResponse for a completed/abandoned session."""
        session_doc = await self._require_session(user_id=user_id, session_id=session_id)
        if session_doc.diagnostic_summary is None:
            raise InvalidStateTransitionError(
                "Session diagnostic summary is available only after calling POST /complete.",
                details={"session_id": str(session_id), "status": session_doc.status},
            )
        return session_doc.diagnostic_summary

    def _build_improvement_points(
        self,
        *,
        session_doc: SessionDocument,
        session_errors: list[LearningUnitDocument],
        avg_hesitation: float,
        avg_wpm: float,
    ) -> list[ImprovementPointDTO]:
        """Extract 1 to 3 exact improvement points without leaking Stage 1 target_correction."""
        points: list[ImprovementPointDTO] = []
        seen_titles: set[str] = set()

        for err in session_errors:
            if len(points) >= 3:
                break
            cat = err.error_category or ErrorCategory.VERB_TENSE
            if cat == ErrorCategory.LEXICAL_COLLOCATION:
                dimension: Literal["grammar", "collocation", "fluency_hesitation"] = "collocation"
            elif cat == ErrorCategory.PRONUNCIATION_INTELLIGIBILITY:
                dimension = "fluency_hesitation"
            else:
                dimension = "grammar"

            # Never reveal target_correction while ErrorNode is in Stage 1 (attempt_count <= 1)
            can_show_target = (
                err.feedback_state
                in {
                    FeedbackState.RECAST_SHOWN,
                    FeedbackState.REFORMULATION_VERIFIED,
                    FeedbackState.RESOLVED,
                }
                and err.recast_shown
            )
            title = f"{cat.value.replace('_', ' ').title()}"
            if title in seen_titles:
                continue
            seen_titles.add(title)

            detail = (
                err.contrastive_explanation
                if can_show_target and err.contrastive_explanation
                else (
                    err.last_hint_prompt
                    or f"Refine {cat.value.replace('_', ' ')} accuracy under active production."
                )
            )
            points.append(
                ImprovementPointDTO(
                    dimension=dimension,
                    title=title,
                    detail=detail,
                    example_span=err.original_span or None,
                    target_form=err.target_correction if can_show_target else None,
                )
            )

        has_fluency = any(p.dimension == "fluency_hesitation" for p in points)
        if not has_fluency and len(points) < 3:
            if session_doc.modality == Modality.SPEAKING and avg_hesitation >= 0.15:
                hesitation_pct = round(avg_hesitation * 100)
                wpm_note = f" at ~{round(avg_wpm)} wpm" if avg_wpm > 0 else ""
                points.append(
                    ImprovementPointDTO(
                        dimension="fluency_hesitation",
                        title="Oral Fluency & Pauses",
                        detail=(
                            f"Hesitation pauses reached {hesitation_pct}%{wpm_note}; practice "
                            "anchoring key connectors before starting each clause."
                        ),
                    )
                )
            elif session_doc.recorded_backtracks >= 3:
                points.append(
                    ImprovementPointDTO(
                        dimension="fluency_hesitation",
                        title="Automaticity in Writing",
                        detail=(
                            f"Detected {session_doc.recorded_backtracks} edit backtracks; aim for "
                            "continuous clause drafting before reviewing form."
                        ),
                    )
                )

        if not points:
            hesitation_pct = round(avg_hesitation * 100)
            points.append(
                ImprovementPointDTO(
                    dimension="fluency_hesitation",
                    title="Production Fluency & Lexical Precision",
                    detail=(
                        f"Clean session with {session_doc.word_count} words across "
                        f"{round(session_doc.active_production_seconds)}s "
                        f"({hesitation_pct}% hesitation). Next step: weave C1 connectors into "
                        "longer spontaneous turns."
                    ),
                )
            )

        return points[:3]

    def _build_tomorrows_fsrs_plan(
        self,
        *,
        all_units: list[LearningUnitDocument],
        now_utc: datetime,
    ) -> TomorrowsFsrsPlanDTO:
        tomorrow_cutoff = now_utc + timedelta(hours=36)
        due_items: list[tuple[LearningUnitDocument, float]] = []
        for unit in all_units:
            if (
                not unit.noticed
                or unit.fsrs.target_reached
                or unit.feedback_state == FeedbackState.RESOLVED
            ):
                continue
            ret_tomorrow = compute_unit_retrievability(
                unit.fsrs,
                tomorrow_cutoff,
                self._fsrs_scheduler.fsrs_factor,
                self._fsrs_scheduler.fsrs_decay,
            )
            if unit.fsrs.due_at <= tomorrow_cutoff or ret_tomorrow < 0.90:
                due_items.append((unit, ret_tomorrow))

        due_items.sort(key=lambda pair: (pair[0].fsrs.due_at, pair[1], str(pair[0].unit_id)))
        total_est_seconds = sum(9 if ret < 0.90 else 3 for _, ret in due_items)
        priority_items = [
            TomorrowReviewItemDTO(
                unit_id=unit.unit_id,
                unit_type=unit.unit_type.value,
                label=unit.original_span or unit.canonical_text,
                due_at=unit.fsrs.due_at,
                estimated_seconds=9 if ret < 0.90 else 3,
                retrievability_pct=max(0, min(100, round(ret * 100))),
            )
            for unit, ret in due_items[:5]
        ]
        return TomorrowsFsrsPlanDTO(
            due_tomorrow_count=len(due_items),
            estimated_duration_seconds=total_est_seconds,
            priority_items=priority_items,
        )
