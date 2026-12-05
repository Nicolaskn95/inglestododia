"""Memory RAG repository port with parity-matched MongoDB $vectorSearch and InMemory adapters."""

from __future__ import annotations

import asyncio
import logging
import re
from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import OperationFailure

from core.embeddings import cosine_similarity
from core.exceptions import VectorPollutionError
from core.indexes import vector_score_to_cosine
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage, ReviewLogRecord
from features.memory_rag.schemas import (
    AffectiveFrictionEvent,
    ContextPoolItem,
    EpisodicSummaryDocument,
    LearningUnitDocument,
    NoticingSpanRecord,
    PendingOccurrenceRecord,
    SessionContextBundle,
    UnitType,
)

logger = logging.getLogger(__name__)

MAX_ATOMIC_VECTOR_TOKENS: int = 150
WATCHLIST_LIMIT: int = 5
COST_SEC_HIGH_RETRIEVABILITY: float = 3.0
COST_SEC_LOW_RETRIEVABILITY: float = 9.0
_TOKEN_RE = re.compile(r"[a-zA-Z0-9']+")
_ALL_USER_COLLECTIONS: tuple[str, ...] = (
    "users",
    "cefr_assessments",
    "user_gamification",
    "learning_units",
    "sessions",
    "review_logs",
    "episodic_summaries",
    "session_transcripts",
    "affective_friction_events",
    "noticing_spans",
    "explicit_choices",
    "pending_occurrences",
    "learner_profiles",
)


def _token_count(text: str) -> int:
    return len(_TOKEN_RE.findall(text))


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _assessment_sort_key(doc: Mapping[str, object]) -> tuple[datetime, str]:
    raw_ts = doc.get("assessed_at") if doc.get("assessed_at") is not None else doc.get("created_at")
    parsed_ts = datetime.min.replace(tzinfo=UTC)
    if isinstance(raw_ts, datetime):
        parsed_ts = _ensure_utc(raw_ts)
    elif isinstance(raw_ts, str) and raw_ts.strip():
        try:
            parsed_ts = _ensure_utc(datetime.fromisoformat(raw_ts))
        except ValueError:
            parsed_ts = datetime.min.replace(tzinfo=UTC)
    return parsed_ts, str(doc.get("assessment_id", ""))


def compute_unit_retrievability(
    fsrs_state: FSRSCardState,
    now_utc: datetime,
    fsrs_factor: float,
    fsrs_decay: float,
) -> float:
    """Power-law retrievability matching MongoDB $vectorSearch aggregation and py-fsrs."""
    if fsrs_state.last_review_at is None or fsrs_state.stability <= 0.0:
        return 0.0
    now_norm = _ensure_utc(now_utc)
    last_norm = _ensure_utc(fsrs_state.last_review_at)
    elapsed_days = max(0.0, (now_norm - last_norm).total_seconds() / 86400.0)
    raw = (1.0 + fsrs_factor * (elapsed_days / max(fsrs_state.stability, 0.01))) ** fsrs_decay
    return max(0.0, min(1.0, float(raw)))


def compute_hybrid_score(
    retrievability: float,
    topic_similarity: float,
    difficulty: float,
) -> float:
    """Deterministic hybrid score matching docs/pedagogy-engine.md §3.2."""
    return (
        0.60 * (1.0 - retrievability)
        + 0.30 * max(topic_similarity, 0.0)
        + 0.10 * (difficulty / 10.0)
    )


def validate_atomic_learning_unit(
    payload: LearningUnitDocument | Mapping[str, object],
) -> LearningUnitDocument:
    """Reject raw transcripts, disallowed unit_types, or payloads > 150 tokens."""
    if isinstance(payload, Mapping):
        unit_type_val = payload.get("unit_type")
        if unit_type_val not in {UnitType.ERROR_NODE.value, UnitType.ACTIVE_CHUNK.value}:
            raise VectorPollutionError(
                f"Disallowed unit_type '{unit_type_val}' for atomic learning_units vector store.",
                details={"unit_type": str(unit_type_val)},
            )
        for text_key in (
            "embedding_text",
            "canonical_text",
            "original_span",
            "raw_transcript",
            "text",
        ):
            raw_text = payload.get(text_key)
            if isinstance(raw_text, str) and _token_count(raw_text) > MAX_ATOMIC_VECTOR_TOKENS:
                raise VectorPollutionError(
                    f"Field '{text_key}' exceeds the 150-token atomic vector store limit.",
                    details={"field": text_key, "tokens": _token_count(raw_text)},
                )
        unit = LearningUnitDocument.model_validate(payload)
    else:
        unit = payload

    for field_name, text_val in (
        ("embedding_text", unit.embedding_text),
        ("canonical_text", unit.canonical_text),
        ("original_span", unit.original_span),
    ):
        if _token_count(text_val) > MAX_ATOMIC_VECTOR_TOKENS:
            raise VectorPollutionError(
                f"Field '{field_name}' exceeds the 150-token atomic vector store limit.",
                details={"field": field_name, "tokens": _token_count(text_val)},
            )
    return unit


def validate_atomic_episodic_summary(summary: EpisodicSummaryDocument) -> EpisodicSummaryDocument:
    """Ensure episodic summary embedding payload obeys the 150-token atomic ceiling."""
    if _token_count(summary.embedding_text) > MAX_ATOMIC_VECTOR_TOKENS:
        raise VectorPollutionError(
            "EpisodicSummary embedding_text exceeds the 150-token atomic vector limit.",
            details={"tokens": _token_count(summary.embedding_text)},
        )
    return summary


def _rank_context_pools_from_units(
    *,
    units: list[LearningUnitDocument],
    topic_embedding: list[float],
    now_utc: datetime,
    fsrs_factor: float,
    fsrs_decay: float,
    target_limit: Literal[2, 3],
    consolidated_limit: Literal[17, 18],
    calibration_mode: Literal["normal", "downshift"],
    recent_summaries: list[EpisodicSummaryDocument],
    cefr_band: str,
) -> SessionContextBundle:
    """Shared deterministic ranking math ensuring MongoDB and InMemory exact parity."""
    target_candidates: list[tuple[LearningUnitDocument, float, float, float]] = []
    for unit in units:
        if (
            unit.unit_type == UnitType.ERROR_NODE
            and unit.noticed
            and not unit.fsrs.target_reached
            and unit.feedback_state != FeedbackState.RESOLVED
        ):
            retrievability = compute_unit_retrievability(
                unit.fsrs, now_utc, fsrs_factor, fsrs_decay
            )
            if retrievability < 0.90:
                sim = cosine_similarity(topic_embedding, unit.embedding)
                hybrid = compute_hybrid_score(retrievability, sim, unit.fsrs.difficulty)
                target_candidates.append((unit, sim, retrievability, hybrid))

    # Partition by error_category for diversity (category_rank)
    by_category: dict[str, list[tuple[LearningUnitDocument, float, float, float]]] = defaultdict(
        list
    )
    for item in target_candidates:
        cat_key = item[0].error_category.value if item[0].error_category else "unknown"
        by_category[cat_key].append(item)

    ranked_targets: list[tuple[int, float, str, LearningUnitDocument, float, float]] = []
    for cat_items in by_category.values():
        cat_items.sort(key=lambda row: (-row[3], str(row[0].unit_id)))
        for rank_idx, (unit, sim, ret, hybrid) in enumerate(cat_items, start=1):
            ranked_targets.append((rank_idx, -hybrid, str(unit.unit_id), unit, sim, ret))

    ranked_targets.sort(key=lambda row: (row[0], row[1], row[2]))
    selected_targets = [
        ContextPoolItem(
            unit=unit,
            pool_role="target_i_plus_1",
            topic_similarity=sim,
            retrievability=ret,
            rank_score=-neg_hybrid,
        )
        for _rank, neg_hybrid, _uid, unit, sim, ret in ranked_targets[:target_limit]
    ]
    target_ids = {item.unit.unit_id for item in selected_targets}

    # Diagnostic watchlist (up to 5 active ErrorNodes with lowest retrievability < 0.90)
    watchlist_sorted = sorted(
        target_candidates,
        key=lambda row: (row[2], -row[3], str(row[0].unit_id)),
    )
    watchlist_items = [
        ContextPoolItem(
            unit=unit,
            pool_role="target_i_plus_1",
            topic_similarity=sim,
            retrievability=ret,
            rank_score=hybrid,
        )
        for unit, sim, ret, hybrid in watchlist_sorted[:WATCHLIST_LIMIT]
    ]

    # Consolidated pool (i): retrievability >= 0.90, active_chunk or procedural error_node
    consolidated_candidates: list[tuple[LearningUnitDocument, float, float]] = []
    for unit in units:
        if not unit.noticed or unit.unit_id in target_ids:
            continue
        is_consolidated_eligible = unit.unit_type == UnitType.ACTIVE_CHUNK or (
            unit.unit_type == UnitType.ERROR_NODE and unit.memory_stage == MemoryStage.PROCEDURAL
        )
        if not is_consolidated_eligible:
            continue
        retrievability = compute_unit_retrievability(unit.fsrs, now_utc, fsrs_factor, fsrs_decay)
        if retrievability >= 0.90:
            sim = cosine_similarity(topic_embedding, unit.embedding)
            consolidated_candidates.append((unit, sim, retrievability))

    consolidated_candidates.sort(
        key=lambda row: (-row[1], -row[0].fsrs.stability, str(row[0].unit_id))
    )
    selected_consolidated = [
        ContextPoolItem(
            unit=unit,
            pool_role="consolidated_i",
            topic_similarity=sim,
            retrievability=ret,
            rank_score=sim,
        )
        for unit, sim, ret in consolidated_candidates[:consolidated_limit]
    ]

    cold_start_fill = max(0, consolidated_limit - len(selected_consolidated))
    return SessionContextBundle(
        calibration_mode=calibration_mode,
        target_slots_budget=target_limit,
        consolidated_slots_budget=consolidated_limit,
        consolidated_items=selected_consolidated,
        target_items=selected_targets,
        watchlist_error_nodes=watchlist_items,
        recent_episodic_summaries=recent_summaries[:2],
        cold_start_fill_count=cold_start_fill,
        cefr_band=cefr_band,
    )


class MemoryRAGRepositoryPort(Protocol):
    """Port abstracting atomic vector memory, FSRS logs, noticing spans, and sessions."""

    async def upsert(
        self,
        payload: LearningUnitDocument | EpisodicSummaryDocument | Mapping[str, object],
    ) -> LearningUnitDocument | EpisodicSummaryDocument:
        """Persist an atomic unit or episodic summary; raise VectorPollutionError otherwise."""
        ...

    async def upsert_learning_unit(
        self,
        unit: LearningUnitDocument | Mapping[str, object],
    ) -> LearningUnitDocument:
        """Insert or replace an atomic LearningUnitDocument with anti-pollution enforcement."""
        ...

    async def get_learning_unit(
        self,
        user_id: UUID,
        unit_id: UUID,
    ) -> LearningUnitDocument | None:
        """Fetch a single learning unit belonging to user_id."""
        ...

    async def list_learning_units(
        self,
        user_id: UUID,
        *,
        unit_type: UnitType | None = None,
    ) -> list[LearningUnitDocument]:
        """List all learning units for a user, optionally filtered by unit_type."""
        ...

    async def update_learning_unit(
        self,
        unit: LearningUnitDocument,
    ) -> LearningUnitDocument:
        """Persist updated state for an existing LearningUnitDocument."""
        ...

    async def atomic_update_feedback_state(
        self,
        *,
        user_id: UUID,
        unit_id: UUID,
        expected_state: FeedbackState,
        expected_attempt_count: int,
        updates: dict[str, object],
    ) -> LearningUnitDocument | None:
        """Atomically transition an ErrorNode only if expected_state & attempt_count match."""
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
        """Find highest-similarity duplicate unit above min_cosine (exact cosine in [-1, 1])."""
        ...

    async def build_session_context(
        self,
        *,
        user_id: UUID,
        topic_embedding: list[float],
        now_utc: datetime,
        fsrs_factor: float,
        fsrs_decay: float,
        cefr_band: str = "B2",
        last_session_error_rate: float = 0.0,
        friction_events_7d: int | None = None,
    ) -> SessionContextBundle:
        """Build 17:3 (normal) or 18:2 (downshift) i+1 context bundle + separated watchlist."""
        ...

    async def list_due_warmup_units(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        limit: int,
        fsrs_factor: float,
        fsrs_decay: float,
    ) -> list[tuple[LearningUnitDocument, float]]:
        """List up to `limit` noticed, non-target-reached units due for Block 1 warmup."""
        ...

    async def estimate_due_review_cost_seconds(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        fsrs_factor: float,
        fsrs_decay: float,
    ) -> float:
        """Estimate total seconds required by the current due review queue (3s vs 9s)."""
        ...

    async def count_new_units_created_on_local_date(
        self,
        *,
        user_id: UUID,
        local_date: str,
        user_timezone: str,
    ) -> int:
        """Count new atomic units created on the user's local civil date."""
        ...

    async def upsert_episodic_summary(
        self,
        summary: EpisodicSummaryDocument,
    ) -> EpisodicSummaryDocument:
        """Upsert exactly one EpisodicSummary per (user_id, session_id)."""
        ...

    async def get_episodic_summary_for_date(
        self,
        *,
        user_id: UUID,
        local_date: str,
    ) -> EpisodicSummaryDocument | None:
        """Return the single daily EpisodicSummary for (user_id, local_date), if any."""
        ...

    async def save_pending_occurrence(
        self,
        record: PendingOccurrenceRecord,
    ) -> PendingOccurrenceRecord:
        """Persist an error occurrence kept above the cap (no FSRS card, no vector)."""
        ...

    async def list_pending_occurrences(self, user_id: UUID) -> list[PendingOccurrenceRecord]:
        """List pending occurrences for user_id ordered by created_at."""
        ...

    async def delete_pending_occurrence(self, *, user_id: UUID, occurrence_id: UUID) -> None:
        """Remove a pending occurrence once it was promoted or merged."""
        ...

    async def list_recent_episodic_summaries(
        self,
        *,
        user_id: UUID,
        limit: int = 2,
        within_days: int | None = None,
        now_utc: datetime | None = None,
    ) -> list[EpisodicSummaryDocument]:
        """List recent non-archived episodic summaries."""
        ...

    async def save_raw_transcript(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        raw_transcript: str,
        created_at: datetime,
    ) -> None:
        """Persist raw transcript outside the vector index (no embedding field)."""
        ...

    async def record_friction_event(
        self,
        event: AffectiveFrictionEvent,
    ) -> AffectiveFrictionEvent:
        """Persist an affective friction event (e.g., abandoned session)."""
        ...

    async def count_friction_events_last_days(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        days: int = 7,
    ) -> int:
        """Count affective friction events in the trailing N days."""
        ...

    async def record_explicit_choice(
        self,
        *,
        user_id: UUID,
        kind: str,
        created_at: datetime,
        context: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        """Persist an explicit learner choice that overrides an evidence-based default (p12)."""
        ...

    async def list_explicit_choices(
        self,
        *,
        user_id: UUID,
        kind: str | None = None,
    ) -> list[dict[str, object]]:
        """List explicit choices recorded for user_id (optionally filtered by kind)."""
        ...

    async def get_learner_profile(self, user_id: UUID) -> dict[str, object] | None:
        """Return the learner profile (motivations, goal, preferences, nudges) or None."""
        ...

    async def upsert_learner_profile(self, user_id: UUID, data: Mapping[str, object]) -> None:
        """Replace the learner profile document for user_id (model §7.2-§7.4)."""
        ...

    async def save_noticing_span(self, span: NoticingSpanRecord) -> NoticingSpanRecord:
        """Persist a presented NoticingSpanRecord for 120s confirmation validation."""
        ...

    async def get_noticing_span(
        self,
        user_id: UUID,
        span_id: UUID,
    ) -> NoticingSpanRecord | None:
        """Retrieve a presented NoticingSpanRecord."""
        ...

    async def mark_noticing_confirmed(
        self,
        *,
        user_id: UUID,
        span_id: UUID,
        confirmed_at: datetime,
    ) -> NoticingSpanRecord | None:
        """Mark a NoticingSpanRecord as confirmed."""
        ...

    async def activate_session_noticing_spans(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        now_utc: datetime,
    ) -> list[NoticingSpanRecord]:
        """Activate unstarted scenario Noticing spans once when Block 2 becomes visible."""
        ...

    async def has_canonical_review_on_date(
        self,
        user_id: UUID,
        unit_id: UUID,
        local_review_date: str,
    ) -> bool:
        """Check whether a canonical FSRS review already exists for the local civil date."""
        ...

    async def save_review_log(self, log: ReviewLogRecord) -> None:
        """Persist a review log record."""
        ...

    async def list_review_logs(
        self,
        *,
        user_id: UUID,
        unit_id: UUID | None = None,
        since_utc: datetime | None = None,
    ) -> list[ReviewLogRecord]:
        """List persisted review logs for telemetry or lapse window calculations."""
        ...

    async def save_session(self, session_doc: dict[str, object]) -> None:
        """Persist a session bootstrap or updated session document."""
        ...

    async def get_session(
        self,
        user_id: UUID,
        session_id: UUID,
    ) -> dict[str, object] | None:
        """Retrieve a persisted session document."""
        ...

    async def list_recent_sessions(
        self,
        user_id: UUID,
        limit: int = 10,
    ) -> list[dict[str, object]]:
        """List recent sessions ordered newest-first."""
        ...

    async def get_gamification(self, user_id: UUID) -> dict[str, object] | None:
        """Retrieve persisted gamification state for user_id."""
        ...

    async def upsert_gamification(
        self,
        user_id: UUID,
        data: dict[str, object],
    ) -> None:
        """Upsert gamification state for user_id."""
        ...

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

    async def get_user_by_username_normalized(
        self,
        username_normalized: str,
    ) -> dict[str, object] | None:
        """Retrieve user profile document by normalized username."""
        ...

    async def save_cefr_assessment(self, assessment_doc: dict[str, object]) -> None:
        """Persist a CEFR assessment record in cefr_assessments."""
        ...

    async def get_latest_cefr_assessment(self, user_id: UUID) -> dict[str, object] | None:
        """Retrieve the most recent CEFR assessment record for user_id."""
        ...

    async def list_cefr_assessments(
        self,
        user_id: UUID,
        limit: int = 10,
    ) -> list[dict[str, object]]:
        """List persisted CEFR assessments for user_id ordered newest-first."""
        ...

    async def reset_all_user_data(self) -> dict[str, int]:
        """Delete all documents across all user-scoped collections and return counts."""
        ...


class InMemoryMemoryRAGRepository:
    """Offline in-memory repository with exact mathematical parity to MongoVectorRAGRepository."""

    def __init__(self) -> None:
        self._units: dict[tuple[UUID, UUID], LearningUnitDocument] = {}
        self._summaries: dict[tuple[UUID, str], EpisodicSummaryDocument] = {}
        self._pending_occurrences: dict[tuple[UUID, UUID], PendingOccurrenceRecord] = {}
        self._transcripts: dict[tuple[UUID, UUID], dict[str, object]] = {}
        self._friction_events: list[AffectiveFrictionEvent] = []
        self._explicit_choices: list[dict[str, object]] = []
        self._learner_profiles: dict[UUID, dict[str, object]] = {}
        self._noticing_spans: dict[tuple[UUID, UUID], NoticingSpanRecord] = {}
        self._review_logs: list[ReviewLogRecord] = []
        self._sessions: dict[tuple[UUID, UUID], dict[str, object]] = {}
        self._gamification: dict[UUID, dict[str, object]] = {}
        self._users: dict[UUID, dict[str, object]] = {}
        self._cefr_assessments: dict[tuple[UUID, UUID], dict[str, object]] = {}
        self._lock: asyncio.Lock = asyncio.Lock()

    @property
    def friction_events(self) -> list[AffectiveFrictionEvent]:
        """Expose recorded friction events for deterministic test inspection."""
        return list(self._friction_events)

    @property
    def raw_transcripts(self) -> list[dict[str, object]]:
        """Expose non-vectorized raw transcripts stored outside learning_units."""
        return list(self._transcripts.values())

    async def upsert(
        self,
        payload: LearningUnitDocument | EpisodicSummaryDocument | Mapping[str, object],
    ) -> LearningUnitDocument | EpisodicSummaryDocument:
        """Persist an atomic unit or episodic summary; raise VectorPollutionError otherwise."""
        if isinstance(payload, EpisodicSummaryDocument):
            return await self.upsert_episodic_summary(payload)
        if isinstance(payload, Mapping) and payload.get("unit_type") == "episodic_summary":
            cleaned = {k: v for k, v in payload.items() if k != "unit_type"}
            return await self.upsert_episodic_summary(
                EpisodicSummaryDocument.model_validate(cleaned)
            )
        return await self.upsert_learning_unit(payload)

    async def upsert_learning_unit(
        self,
        unit: LearningUnitDocument | Mapping[str, object],
    ) -> LearningUnitDocument:
        """Validate anti-pollution invariants and store the LearningUnitDocument."""
        validated = validate_atomic_learning_unit(unit)
        async with self._lock:
            self._units[(validated.user_id, validated.unit_id)] = validated.model_copy(deep=True)
        return validated

    async def get_learning_unit(
        self,
        user_id: UUID,
        unit_id: UUID,
    ) -> LearningUnitDocument | None:
        """Fetch a single learning unit by (user_id, unit_id)."""
        unit = self._units.get((user_id, unit_id))
        return unit.model_copy(deep=True) if unit is not None else None

    async def list_learning_units(
        self,
        user_id: UUID,
        *,
        unit_type: UnitType | None = None,
    ) -> list[LearningUnitDocument]:
        """Return all learning units for a user."""
        result = [
            unit.model_copy(deep=True)
            for (uid, _unit_id), unit in self._units.items()
            if uid == user_id and (unit_type is None or unit.unit_type == unit_type)
        ]
        result.sort(key=lambda u: str(u.unit_id))
        return result

    async def update_learning_unit(
        self,
        unit: LearningUnitDocument,
    ) -> LearningUnitDocument:
        """Replace an existing LearningUnitDocument."""
        return await self.upsert_learning_unit(unit)

    async def atomic_update_feedback_state(
        self,
        *,
        user_id: UUID,
        unit_id: UUID,
        expected_state: FeedbackState,
        expected_attempt_count: int,
        updates: dict[str, object],
    ) -> LearningUnitDocument | None:
        """Atomically apply updates only when feedback_state and attempt_count match."""
        async with self._lock:
            existing = self._units.get((user_id, unit_id))
            if existing is None:
                return None
            if (
                existing.feedback_state != expected_state
                or existing.attempt_count != expected_attempt_count
            ):
                return None
            updated = existing.model_copy(update=updates)
            self._units[(user_id, unit_id)] = updated
            return updated.model_copy(deep=True)

    async def find_similar_learning_unit(
        self,
        *,
        user_id: UUID,
        unit_type: UnitType,
        query_embedding: list[float],
        min_cosine: float,
        error_category: ErrorCategory | None = None,
    ) -> tuple[LearningUnitDocument, float] | None:
        """Find best-matching unit with exact cosine similarity >= min_cosine."""
        best_unit: LearningUnitDocument | None = None
        best_sim = -2.0
        for (uid, _unit_id), unit in self._units.items():
            if uid != user_id or unit.unit_type != unit_type:
                continue
            if error_category is not None and unit.error_category != error_category:
                continue
            sim = cosine_similarity(query_embedding, unit.embedding)
            if sim >= min_cosine and (
                sim > best_sim
                or (
                    sim == best_sim
                    and best_unit is not None
                    and str(unit.unit_id) < str(best_unit.unit_id)
                )
            ):
                best_sim = sim
                best_unit = unit
        if best_unit is None:
            return None
        return best_unit.model_copy(deep=True), best_sim

    async def build_session_context(
        self,
        *,
        user_id: UUID,
        topic_embedding: list[float],
        now_utc: datetime,
        fsrs_factor: float,
        fsrs_decay: float,
        cefr_band: str = "B2",
        last_session_error_rate: float = 0.0,
        friction_events_7d: int | None = None,
    ) -> SessionContextBundle:
        """Assemble exact 17:3 (normal) or 18:2 (downshift) i+1 bundle + 5-item watchlist."""
        now_norm = _ensure_utc(now_utc)
        friction_count = (
            friction_events_7d
            if friction_events_7d is not None
            else await self.count_friction_events_last_days(
                user_id=user_id, now_utc=now_norm, days=7
            )
        )
        downshift = friction_count >= 1 or last_session_error_rate > 0.20
        calibration_mode: Literal["normal", "downshift"] = "downshift" if downshift else "normal"
        target_limit: Literal[2, 3] = 2 if downshift else 3
        consolidated_limit: Literal[17, 18] = 18 if downshift else 17

        user_units = await self.list_learning_units(user_id)
        recent_summaries = await self.list_recent_episodic_summaries(user_id=user_id, limit=2)
        return _rank_context_pools_from_units(
            units=user_units,
            topic_embedding=topic_embedding,
            now_utc=now_norm,
            fsrs_factor=fsrs_factor,
            fsrs_decay=fsrs_decay,
            target_limit=target_limit,
            consolidated_limit=consolidated_limit,
            calibration_mode=calibration_mode,
            recent_summaries=recent_summaries,
            cefr_band=cefr_band,
        )

    async def list_due_warmup_units(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        limit: int,
        fsrs_factor: float,
        fsrs_decay: float,
    ) -> list[tuple[LearningUnitDocument, float]]:
        """List due noticed units prioritized by lowest retrievability and earliest due_at."""
        now_norm = _ensure_utc(now_utc)
        candidates: list[tuple[LearningUnitDocument, float]] = []
        for unit in await self.list_learning_units(user_id):
            if not unit.noticed or unit.fsrs.target_reached:
                continue
            if unit.unit_type == UnitType.ERROR_NODE and (
                unit.feedback_state == FeedbackState.RESOLVED
            ):
                continue
            retrievability = compute_unit_retrievability(
                unit.fsrs, now_norm, fsrs_factor, fsrs_decay
            )
            if unit.fsrs.due_at <= now_norm or retrievability < 0.90:
                candidates.append((unit, retrievability))

        candidates.sort(key=lambda row: (row[1], row[0].fsrs.due_at, str(row[0].unit_id)))
        return candidates[:limit]

    async def estimate_due_review_cost_seconds(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        fsrs_factor: float,
        fsrs_decay: float,
    ) -> float:
        """Compute expected seconds required to clear the user's due review backlog."""
        now_norm = _ensure_utc(now_utc)
        total_sec = 0.0
        for unit in await self.list_learning_units(user_id):
            if not unit.noticed or unit.fsrs.target_reached:
                continue
            if unit.fsrs.due_at <= now_norm:
                retrievability = compute_unit_retrievability(
                    unit.fsrs, now_norm, fsrs_factor, fsrs_decay
                )
                total_sec += (
                    COST_SEC_HIGH_RETRIEVABILITY
                    if retrievability >= 0.90
                    else COST_SEC_LOW_RETRIEVABILITY
                )
        return total_sec

    async def count_new_units_created_on_local_date(
        self,
        *,
        user_id: UUID,
        local_date: str,
        user_timezone: str,
    ) -> int:
        """Count units created during the user's specified local civil date."""
        tz = ZoneInfo(user_timezone)
        count = 0
        for (uid, _unit_id), unit in self._units.items():
            if uid != user_id:
                continue
            unit_local_date = _ensure_utc(unit.created_at).astimezone(tz).date().isoformat()
            if unit_local_date == local_date:
                count += 1
        return count

    async def upsert_episodic_summary(
        self,
        summary: EpisodicSummaryDocument,
    ) -> EpisodicSummaryDocument:
        """Upsert exactly one EpisodicSummary per (user_id, session_id)."""
        validated = validate_atomic_episodic_summary(summary)
        key = validated.local_date or str(validated.session_id)
        async with self._lock:
            self._summaries[(validated.user_id, key)] = validated.model_copy(deep=True)
        return validated

    async def get_episodic_summary_for_date(
        self,
        *,
        user_id: UUID,
        local_date: str,
    ) -> EpisodicSummaryDocument | None:
        """Return the daily summary keyed by (user_id, local_date)."""
        found = self._summaries.get((user_id, local_date))
        return found.model_copy(deep=True) if found is not None else None

    async def save_pending_occurrence(
        self,
        record: PendingOccurrenceRecord,
    ) -> PendingOccurrenceRecord:
        """Store a pending occurrence in memory."""
        async with self._lock:
            self._pending_occurrences[(record.user_id, record.occurrence_id)] = record.model_copy(
                deep=True
            )
        return record

    async def list_pending_occurrences(self, user_id: UUID) -> list[PendingOccurrenceRecord]:
        """Return pending occurrences for user_id in creation order."""
        items = [
            rec.model_copy(deep=True)
            for (uid, _oid), rec in self._pending_occurrences.items()
            if uid == user_id
        ]
        items.sort(key=lambda rec: (rec.created_at, str(rec.occurrence_id)))
        return items

    async def delete_pending_occurrence(self, *, user_id: UUID, occurrence_id: UUID) -> None:
        """Drop a pending occurrence."""
        async with self._lock:
            self._pending_occurrences.pop((user_id, occurrence_id), None)

    async def list_recent_episodic_summaries(
        self,
        *,
        user_id: UUID,
        limit: int = 2,
        within_days: int | None = None,
        now_utc: datetime | None = None,
    ) -> list[EpisodicSummaryDocument]:
        """List recent non-archived episodic summaries newest-first."""
        cutoff = (
            _ensure_utc(now_utc) - timedelta(days=within_days)
            if (within_days is not None and now_utc is not None)
            else None
        )
        items = [
            summary.model_copy(deep=True)
            for (uid, _key), summary in self._summaries.items()
            if uid == user_id
            and not summary.is_archived
            and (cutoff is None or summary.created_at >= cutoff)
        ]
        items.sort(key=lambda s: (s.created_at, str(s.summary_id)), reverse=True)
        return items[:limit]

    async def save_raw_transcript(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        raw_transcript: str,
        created_at: datetime,
    ) -> None:
        """Store raw transcript in non-vectorized transcript storage only."""
        self._transcripts[(user_id, session_id)] = {
            "user_id": str(user_id),
            "session_id": str(session_id),
            "raw_transcript": raw_transcript,
            "created_at": _ensure_utc(created_at),
        }

    async def record_friction_event(
        self,
        event: AffectiveFrictionEvent,
    ) -> AffectiveFrictionEvent:
        """Append an affective friction event."""
        self._friction_events.append(event.model_copy(deep=True))
        return event

    async def count_friction_events_last_days(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        days: int = 7,
    ) -> int:
        """Count friction events for user_id within trailing `days`."""
        cutoff = _ensure_utc(now_utc) - timedelta(days=days)
        return sum(
            1
            for evt in self._friction_events
            if evt.user_id == user_id and evt.created_at >= cutoff
        )

    async def record_explicit_choice(
        self,
        *,
        user_id: UUID,
        kind: str,
        created_at: datetime,
        context: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        """Append an explicit choice record."""
        record: dict[str, object] = {
            "choice_id": str(uuid4()),
            "user_id": str(user_id),
            "kind": kind,
            "created_at": _ensure_utc(created_at),
            "context": dict(context or {}),
        }
        self._explicit_choices.append(record)
        return dict(record)

    async def list_explicit_choices(
        self,
        *,
        user_id: UUID,
        kind: str | None = None,
    ) -> list[dict[str, object]]:
        """Return explicit choices for user_id in insertion order."""
        return [
            dict(rec)
            for rec in self._explicit_choices
            if rec["user_id"] == str(user_id) and (kind is None or rec["kind"] == kind)
        ]

    async def get_learner_profile(self, user_id: UUID) -> dict[str, object] | None:
        """Return a copy of the in-memory learner profile."""
        doc = self._learner_profiles.get(user_id)
        return dict(doc) if doc is not None else None

    async def upsert_learner_profile(self, user_id: UUID, data: Mapping[str, object]) -> None:
        """Replace the in-memory learner profile."""
        doc = dict(data)
        doc["user_id"] = str(user_id)
        self._learner_profiles[user_id] = doc

    async def save_noticing_span(self, span: NoticingSpanRecord) -> NoticingSpanRecord:
        """Persist a NoticingSpanRecord."""
        self._noticing_spans[(span.user_id, span.span_id)] = span.model_copy(deep=True)
        return span

    async def get_noticing_span(
        self,
        user_id: UUID,
        span_id: UUID,
    ) -> NoticingSpanRecord | None:
        """Retrieve a NoticingSpanRecord."""
        rec = self._noticing_spans.get((user_id, span_id))
        return rec.model_copy(deep=True) if rec is not None else None

    async def mark_noticing_confirmed(
        self,
        *,
        user_id: UUID,
        span_id: UUID,
        confirmed_at: datetime,
    ) -> NoticingSpanRecord | None:
        """Mark NoticingSpanRecord confirmed."""
        async with self._lock:
            existing = self._noticing_spans.get((user_id, span_id))
            if existing is None:
                return None
            updated = existing.model_copy(
                update={"confirmed": True, "confirmed_at": _ensure_utc(confirmed_at)}
            )
            self._noticing_spans[(user_id, span_id)] = updated
            return updated.model_copy(deep=True)

    async def activate_session_noticing_spans(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        now_utc: datetime,
    ) -> list[NoticingSpanRecord]:
        """Idempotently start the 120s window on first Block 2 presentation."""
        normalized_now = _ensure_utc(now_utc)
        assert normalized_now is not None
        async with self._lock:
            results: list[NoticingSpanRecord] = []
            for key, rec in list(self._noticing_spans.items()):
                if rec.user_id != user_id or rec.session_id != session_id:
                    continue
                if not rec.confirmed and not rec.activated:
                    updated = rec.model_copy(
                        update={"activated": True, "presented_at": normalized_now}
                    )
                    self._noticing_spans[key] = updated
                    results.append(updated.model_copy(deep=True))
                else:
                    results.append(rec.model_copy(deep=True))
            return results

    async def has_canonical_review_on_date(
        self,
        user_id: UUID,
        unit_id: UUID,
        local_review_date: str,
    ) -> bool:
        """Return True if a canonical review was already logged on local_review_date."""
        return any(
            log.user_id == user_id
            and log.unit_id == unit_id
            and log.local_review_date == local_review_date
            and log.is_canonical_daily_review
            for log in self._review_logs
        )

    async def save_review_log(self, log: ReviewLogRecord) -> None:
        """Append a review log entry."""
        self._review_logs.append(log.model_copy(deep=True))

    async def list_review_logs(
        self,
        *,
        user_id: UUID,
        unit_id: UUID | None = None,
        since_utc: datetime | None = None,
    ) -> list[ReviewLogRecord]:
        """List review logs matching filters."""
        cutoff = _ensure_utc(since_utc) if since_utc is not None else None
        return [
            log.model_copy(deep=True)
            for log in self._review_logs
            if log.user_id == user_id
            and (unit_id is None or log.unit_id == unit_id)
            and (cutoff is None or log.reviewed_at >= cutoff)
        ]

    async def save_session(self, session_doc: dict[str, object]) -> None:
        """Store a session document keyed by (user_id, session_id)."""
        user_id = UUID(str(session_doc["user_id"]))
        session_id = UUID(str(session_doc["session_id"]))
        self._sessions[(user_id, session_id)] = dict(session_doc)

    async def get_session(
        self,
        user_id: UUID,
        session_id: UUID,
    ) -> dict[str, object] | None:
        """Retrieve a stored session document."""
        doc = self._sessions.get((user_id, session_id))
        return dict(doc) if doc is not None else None

    async def list_recent_sessions(
        self,
        user_id: UUID,
        limit: int = 10,
    ) -> list[dict[str, object]]:
        """List recent sessions sorted by created_at descending."""
        docs = [dict(doc) for (uid, _sid), doc in self._sessions.items() if uid == user_id]
        docs.sort(key=lambda d: str(d.get("created_at", "")), reverse=True)
        return docs[:limit]

    async def get_gamification(self, user_id: UUID) -> dict[str, object] | None:
        """Retrieve gamification document."""
        doc = self._gamification.get(user_id)
        return dict(doc) if doc is not None else None

    async def upsert_gamification(
        self,
        user_id: UUID,
        data: dict[str, object],
    ) -> None:
        """Upsert gamification document."""
        self._gamification[user_id] = dict(data)

    async def get_user_profile(self, user_id: UUID) -> dict[str, object] | None:
        """Retrieve user profile document."""
        doc = self._users.get(user_id)
        return dict(doc) if doc is not None else None

    async def upsert_user_profile(
        self,
        user_id: UUID,
        data: dict[str, object],
    ) -> None:
        """Upsert user profile document."""
        doc = dict(data)
        doc["user_id"] = str(user_id)
        self._users[user_id] = doc

    async def get_user_by_username_normalized(
        self,
        username_normalized: str,
    ) -> dict[str, object] | None:
        """Retrieve user profile document by normalized username."""
        for doc in self._users.values():
            if doc.get("username_normalized") == username_normalized:
                return dict(doc)
        return None

    async def save_cefr_assessment(self, assessment_doc: dict[str, object]) -> None:
        """Persist a CEFR assessment record keyed by (user_id, assessment_id)."""
        doc = dict(assessment_doc)
        user_id = UUID(str(doc["user_id"]))
        assessment_id = UUID(str(doc["assessment_id"]))
        doc["user_id"] = str(user_id)
        doc["assessment_id"] = str(assessment_id)
        raw_assessed = doc.get("assessed_at")
        if isinstance(raw_assessed, datetime):
            doc["assessed_at"] = _ensure_utc(raw_assessed)
        raw_created = doc.get("created_at")
        if isinstance(raw_created, datetime):
            doc["created_at"] = _ensure_utc(raw_created)
        async with self._lock:
            self._cefr_assessments[(user_id, assessment_id)] = doc

    async def get_latest_cefr_assessment(self, user_id: UUID) -> dict[str, object] | None:
        """Retrieve the most recent CEFR assessment ordered by assessed_at descending."""
        items = await self.list_cefr_assessments(user_id, limit=1)
        return items[0] if items else None

    async def list_cefr_assessments(
        self,
        user_id: UUID,
        limit: int = 10,
    ) -> list[dict[str, object]]:
        """List persisted CEFR assessments for user_id ordered newest-first."""
        if limit <= 0:
            return []
        docs = [dict(doc) for (uid, _aid), doc in self._cefr_assessments.items() if uid == user_id]
        docs.sort(key=_assessment_sort_key, reverse=True)
        return docs[:limit]

    async def reset_all_user_data(self) -> dict[str, int]:
        """Clear all in-memory user-scoped stores and return deleted counts per collection."""
        async with self._lock:
            counts = {
                "users": len(self._users),
                "cefr_assessments": len(self._cefr_assessments),
                "user_gamification": len(self._gamification),
                "learning_units": len(self._units),
                "sessions": len(self._sessions),
                "review_logs": len(self._review_logs),
                "episodic_summaries": len(self._summaries),
                "session_transcripts": len(self._transcripts),
                "affective_friction_events": len(self._friction_events),
                "noticing_spans": len(self._noticing_spans),
                "explicit_choices": len(self._explicit_choices),
                "pending_occurrences": len(self._pending_occurrences),
                "learner_profiles": len(self._learner_profiles),
            }
            self._users.clear()
            self._cefr_assessments.clear()
            self._gamification.clear()
            self._units.clear()
            self._sessions.clear()
            self._review_logs.clear()
            self._summaries.clear()
            self._transcripts.clear()
            self._friction_events.clear()
            self._noticing_spans.clear()
            self._explicit_choices.clear()
            self._pending_occurrences.clear()
            self._learner_profiles.clear()
            return counts


class MongoVectorRAGRepository:
    """Production MongoDB Atlas Local repository executing native $vectorSearch pipelines."""

    def __init__(self, db: AsyncDatabase[dict[str, object]]) -> None:
        self._db: AsyncDatabase[dict[str, object]] = db

    async def upsert(
        self,
        payload: LearningUnitDocument | EpisodicSummaryDocument | Mapping[str, object],
    ) -> LearningUnitDocument | EpisodicSummaryDocument:
        """Persist an atomic unit or episodic summary; raise VectorPollutionError otherwise."""
        if isinstance(payload, EpisodicSummaryDocument):
            return await self.upsert_episodic_summary(payload)
        if isinstance(payload, Mapping) and payload.get("unit_type") == "episodic_summary":
            cleaned = {k: v for k, v in payload.items() if k != "unit_type"}
            return await self.upsert_episodic_summary(
                EpisodicSummaryDocument.model_validate(cleaned)
            )
        return await self.upsert_learning_unit(payload)

    async def upsert_learning_unit(
        self,
        unit: LearningUnitDocument | Mapping[str, object],
    ) -> LearningUnitDocument:
        """Validate anti-pollution invariants and upsert into learning_units."""
        validated = validate_atomic_learning_unit(unit)
        doc = validated.to_mongo_doc()
        await self._db["learning_units"].replace_one(
            {"_id": str(validated.unit_id), "user_id": str(validated.user_id)},
            doc,
            upsert=True,
        )
        return validated

    async def get_learning_unit(
        self,
        user_id: UUID,
        unit_id: UUID,
    ) -> LearningUnitDocument | None:
        """Fetch a learning unit by _id and user_id."""
        doc = await self._db["learning_units"].find_one(
            {"_id": str(unit_id), "user_id": str(user_id)}
        )
        if doc is None:
            return None
        return LearningUnitDocument.from_mongo_doc(doc)

    async def list_learning_units(
        self,
        user_id: UUID,
        *,
        unit_type: UnitType | None = None,
    ) -> list[LearningUnitDocument]:
        """List learning units for user_id sorted deterministically by _id."""
        query: dict[str, object] = {"user_id": str(user_id)}
        if unit_type is not None:
            query["unit_type"] = unit_type.value
        cursor = self._db["learning_units"].find(query).sort("_id", 1)
        docs = await cursor.to_list(length=None)
        return [LearningUnitDocument.from_mongo_doc(doc) for doc in docs]

    async def update_learning_unit(
        self,
        unit: LearningUnitDocument,
    ) -> LearningUnitDocument:
        """Persist updated LearningUnitDocument."""
        return await self.upsert_learning_unit(unit)

    async def atomic_update_feedback_state(
        self,
        *,
        user_id: UUID,
        unit_id: UUID,
        expected_state: FeedbackState,
        expected_attempt_count: int,
        updates: dict[str, object],
    ) -> LearningUnitDocument | None:
        """Execute atomic find_one_and_update enforcing feedback_state and attempt_count."""
        mongo_set: dict[str, object] = {}
        for key, value in updates.items():
            if isinstance(value, FSRSCardState):
                mongo_set["fsrs"] = value.model_dump(mode="python")
                mongo_set["target_reached"] = value.target_reached
            elif (
                isinstance(value, (FeedbackState, MemoryStage))
                or hasattr(value, "value")
                and isinstance(value.value, str)
            ):
                mongo_set[key] = value.value
            else:
                mongo_set[key] = value

        doc = await self._db["learning_units"].find_one_and_update(
            {
                "_id": str(unit_id),
                "user_id": str(user_id),
                "feedback_state": expected_state.value,
                "attempt_count": expected_attempt_count,
            },
            {"$set": mongo_set},
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return LearningUnitDocument.from_mongo_doc(doc)

    async def find_similar_learning_unit(
        self,
        *,
        user_id: UUID,
        unit_type: UnitType,
        query_embedding: list[float],
        min_cosine: float,
        error_category: ErrorCategory | None = None,
    ) -> tuple[LearningUnitDocument, float] | None:
        """Search for near-duplicate atomic units via $vectorSearch with cosine parity."""
        vs_filter: dict[str, object] = {
            "user_id": str(user_id),
            "unit_type": unit_type.value,
        }
        if error_category is not None:
            vs_filter["error_category"] = error_category.value

        pipeline: list[dict[str, object]] = [
            {
                "$vectorSearch": {
                    "index": "learning_units_vector_idx",
                    "path": "embedding",
                    "queryVector": query_embedding,
                    "numCandidates": 60,
                    "limit": 5,
                    "filter": vs_filter,
                }
            },
            {
                "$addFields": {
                    "vector_score": {"$meta": "vectorSearchScore"},
                }
            },
        ]
        try:
            async with await self._db["learning_units"].aggregate(pipeline) as cursor:
                docs = await cursor.to_list(length=5)
            for doc in docs:
                raw_score = float(doc.pop("vector_score", 0.0))
                cosine = vector_score_to_cosine(raw_score)
                if cosine >= min_cosine:
                    return LearningUnitDocument.from_mongo_doc(doc), cosine
            return None
        except OperationFailure as exc:
            logger.warning(
                "$vectorSearch unavailable during deduplication, using exact cosine fallback: %s",
                exc,
            )
            units = await self.list_learning_units(user_id, unit_type=unit_type)
            best_unit: LearningUnitDocument | None = None
            best_sim = -2.0
            for unit in units:
                if error_category is not None and unit.error_category != error_category:
                    continue
                sim = cosine_similarity(query_embedding, unit.embedding)
                if sim >= min_cosine and sim > best_sim:
                    best_sim = sim
                    best_unit = unit
            return (best_unit, best_sim) if best_unit is not None else None

    @staticmethod
    def _retrievability_expr(
        now_utc: datetime,
        fsrs_factor: float,
        fsrs_decay: float,
    ) -> dict[str, object]:
        return {
            "$cond": [
                {"$eq": ["$fsrs.last_review_at", None]},
                0.0,
                {
                    "$pow": [
                        {
                            "$add": [
                                1.0,
                                {
                                    "$multiply": [
                                        fsrs_factor,
                                        {
                                            "$divide": [
                                                {
                                                    "$max": [
                                                        0.0,
                                                        {
                                                            "$divide": [
                                                                {
                                                                    "$subtract": [
                                                                        now_utc,
                                                                        "$fsrs.last_review_at",
                                                                    ]
                                                                },
                                                                86400000.0,
                                                            ]
                                                        },
                                                    ]
                                                },
                                                {"$max": ["$fsrs.stability", 0.01]},
                                            ]
                                        },
                                    ]
                                },
                            ]
                        },
                        fsrs_decay,
                    ]
                },
            ]
        }

    async def _run_aggregate(
        self,
        collection_name: str,
        pipeline: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        async with await self._db[collection_name].aggregate(pipeline) as cursor:
            return await cursor.to_list(length=None)

    async def build_session_context(
        self,
        *,
        user_id: UUID,
        topic_embedding: list[float],
        now_utc: datetime,
        fsrs_factor: float,
        fsrs_decay: float,
        cefr_band: str = "B2",
        last_session_error_rate: float = 0.0,
        friction_events_7d: int | None = None,
    ) -> SessionContextBundle:
        """Execute parallel MongoDB $vectorSearch pipelines for i+1 context assembly (§3.2)."""
        now_norm = _ensure_utc(now_utc)
        friction_count = (
            friction_events_7d
            if friction_events_7d is not None
            else await self.count_friction_events_last_days(
                user_id=user_id, now_utc=now_norm, days=7
            )
        )
        downshift = friction_count >= 1 or last_session_error_rate > 0.20
        calibration_mode: Literal["normal", "downshift"] = "downshift" if downshift else "normal"
        target_limit: Literal[2, 3] = 2 if downshift else 3
        consolidated_limit: Literal[17, 18] = 18 if downshift else 17

        ret_expr = self._retrievability_expr(now_norm, fsrs_factor, fsrs_decay)
        target_pipeline: list[dict[str, object]] = [
            {
                "$vectorSearch": {
                    "index": "learning_units_vector_idx",
                    "path": "embedding",
                    "queryVector": topic_embedding,
                    "numCandidates": 150,
                    "limit": 60,
                    "filter": {
                        "user_id": str(user_id),
                        "unit_type": "error_node",
                        "noticed": True,
                        "target_reached": False,
                        "feedback_state": {"$ne": "resolved"},
                    },
                }
            },
            {
                "$addFields": {
                    "topic_similarity": {
                        "$subtract": [{"$multiply": [{"$meta": "vectorSearchScore"}, 2.0]}, 1.0]
                    },
                    "retrievability": ret_expr,
                }
            },
            {"$match": {"retrievability": {"$lt": 0.90}}},
            {
                "$addFields": {
                    "hybrid_score": {
                        "$add": [
                            {"$multiply": [0.60, {"$subtract": [1.0, "$retrievability"]}]},
                            {"$multiply": [0.30, {"$max": ["$topic_similarity", 0.0]}]},
                            {"$multiply": [0.10, {"$divide": ["$fsrs.difficulty", 10.0]}]},
                        ]
                    }
                }
            },
            {"$sort": {"hybrid_score": -1, "_id": 1}},
            {
                "$group": {
                    "_id": "$error_category",
                    "docs": {"$push": "$$ROOT"},
                }
            },
            {"$unwind": {"path": "$docs", "includeArrayIndex": "category_rank_zero"}},
            {
                "$replaceRoot": {
                    "newRoot": {
                        "$mergeObjects": [
                            "$docs",
                            {"category_rank": {"$add": ["$category_rank_zero", 1]}},
                        ]
                    }
                }
            },
            {"$sort": {"category_rank": 1, "hybrid_score": -1, "_id": 1}},
            {"$limit": target_limit},
            {"$addFields": {"pool_role": "target_i_plus_1", "rank_score": "$hybrid_score"}},
        ]

        watchlist_pipeline: list[dict[str, object]] = [
            *target_pipeline[:4],
            {"$sort": {"retrievability": 1, "hybrid_score": -1, "_id": 1}},
            {"$limit": WATCHLIST_LIMIT},
            {"$addFields": {"pool_role": "target_i_plus_1", "rank_score": "$hybrid_score"}},
        ]

        consolidated_pipeline: list[dict[str, object]] = [
            {
                "$vectorSearch": {
                    "index": "learning_units_vector_idx",
                    "path": "embedding",
                    "queryVector": topic_embedding,
                    "numCandidates": 150,
                    "limit": 80,
                    "filter": {"user_id": str(user_id), "noticed": True},
                }
            },
            {
                "$addFields": {
                    "topic_similarity": {
                        "$subtract": [{"$multiply": [{"$meta": "vectorSearchScore"}, 2.0]}, 1.0]
                    },
                    "retrievability": ret_expr,
                }
            },
            {
                "$match": {
                    "retrievability": {"$gte": 0.90},
                    "$or": [
                        {"unit_type": "active_chunk"},
                        {"unit_type": "error_node", "memory_stage": "procedural"},
                    ],
                }
            },
            {"$sort": {"topic_similarity": -1, "fsrs.stability": -1, "_id": 1}},
            {"$limit": consolidated_limit},
            {"$addFields": {"pool_role": "consolidated_i", "rank_score": "$topic_similarity"}},
        ]

        try:
            target_docs, watchlist_docs, consolidated_docs, recent_summaries = await asyncio.gather(
                self._run_aggregate("learning_units", target_pipeline),
                self._run_aggregate("learning_units", watchlist_pipeline),
                self._run_aggregate("learning_units", consolidated_pipeline),
                self.list_recent_episodic_summaries(user_id=user_id, limit=2),
            )

            target_items = [
                ContextPoolItem(
                    unit=LearningUnitDocument.from_mongo_doc(doc),
                    pool_role="target_i_plus_1",
                    topic_similarity=float(doc["topic_similarity"]),
                    retrievability=float(doc["retrievability"]),
                    rank_score=float(doc["rank_score"]),
                )
                for doc in target_docs
            ]
            target_ids = {item.unit.unit_id for item in target_items}

            watchlist_items = [
                ContextPoolItem(
                    unit=LearningUnitDocument.from_mongo_doc(doc),
                    pool_role="target_i_plus_1",
                    topic_similarity=float(doc["topic_similarity"]),
                    retrievability=float(doc["retrievability"]),
                    rank_score=float(doc["rank_score"]),
                )
                for doc in watchlist_docs
            ]

            consolidated_items = [
                ContextPoolItem(
                    unit=LearningUnitDocument.from_mongo_doc(doc),
                    pool_role="consolidated_i",
                    topic_similarity=float(doc["topic_similarity"]),
                    retrievability=float(doc["retrievability"]),
                    rank_score=float(doc["rank_score"]),
                )
                for doc in consolidated_docs
                if UUID(str(doc["_id"])) not in target_ids
            ][:consolidated_limit]

            return SessionContextBundle(
                calibration_mode=calibration_mode,
                target_slots_budget=target_limit,
                consolidated_slots_budget=consolidated_limit,
                consolidated_items=consolidated_items,
                target_items=target_items,
                watchlist_error_nodes=watchlist_items,
                recent_episodic_summaries=recent_summaries[:2],
                cold_start_fill_count=max(0, consolidated_limit - len(consolidated_items)),
                cefr_band=cefr_band,
            )
        except OperationFailure as exc:
            logger.warning(
                "MongoDB $vectorSearch unavailable (index may still be building), "
                "using exact Python cosine fallback: %s",
                exc,
            )
            units, recent_summaries = await asyncio.gather(
                self.list_learning_units(user_id),
                self.list_recent_episodic_summaries(user_id=user_id, limit=2),
            )
            return _rank_context_pools_from_units(
                units=units,
                topic_embedding=topic_embedding,
                now_utc=now_norm,
                fsrs_factor=fsrs_factor,
                fsrs_decay=fsrs_decay,
                target_limit=target_limit,
                consolidated_limit=consolidated_limit,
                calibration_mode=calibration_mode,
                recent_summaries=recent_summaries,
                cefr_band=cefr_band,
            )

    async def list_due_warmup_units(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        limit: int,
        fsrs_factor: float,
        fsrs_decay: float,
    ) -> list[tuple[LearningUnitDocument, float]]:
        """Query noticed, non-target-reached due items for Block 1 active recall warmup."""
        now_norm = _ensure_utc(now_utc)
        cursor = self._db["learning_units"].find(
            {
                "user_id": str(user_id),
                "noticed": True,
                "fsrs.target_reached": False,
                "feedback_state": {"$ne": FeedbackState.RESOLVED.value},
            }
        )
        docs = await cursor.to_list(length=None)
        candidates: list[tuple[LearningUnitDocument, float]] = []
        for doc in docs:
            unit = LearningUnitDocument.from_mongo_doc(doc)
            ret = compute_unit_retrievability(unit.fsrs, now_norm, fsrs_factor, fsrs_decay)
            if unit.fsrs.due_at <= now_norm or ret < 0.90:
                candidates.append((unit, ret))
        candidates.sort(key=lambda row: (row[1], row[0].fsrs.due_at, str(row[0].unit_id)))
        return candidates[:limit]

    async def estimate_due_review_cost_seconds(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        fsrs_factor: float,
        fsrs_decay: float,
    ) -> float:
        """Estimate daily review queue cost in seconds (3s if R>=0.90 else 9s)."""
        now_norm = _ensure_utc(now_utc)
        cursor = self._db["learning_units"].find(
            {
                "user_id": str(user_id),
                "noticed": True,
                "fsrs.target_reached": False,
                "fsrs.due_at": {"$lte": now_norm},
            }
        )
        docs = await cursor.to_list(length=None)
        total_sec = 0.0
        for doc in docs:
            unit = LearningUnitDocument.from_mongo_doc(doc)
            ret = compute_unit_retrievability(unit.fsrs, now_norm, fsrs_factor, fsrs_decay)
            total_sec += (
                COST_SEC_HIGH_RETRIEVABILITY if ret >= 0.90 else COST_SEC_LOW_RETRIEVABILITY
            )
        return total_sec

    async def count_new_units_created_on_local_date(
        self,
        *,
        user_id: UUID,
        local_date: str,
        user_timezone: str,
    ) -> int:
        """Count new learning units created during the user's local civil date."""
        tz = ZoneInfo(user_timezone)
        year, month, day = (int(part) for part in local_date.split("-"))
        start_local = datetime(year, month, day, 0, 0, 0, tzinfo=tz)
        end_local = start_local + timedelta(days=1)
        start_utc = start_local.astimezone(UTC)
        end_utc = end_local.astimezone(UTC)
        return int(
            await self._db["learning_units"].count_documents(
                {
                    "user_id": str(user_id),
                    "created_at": {"$gte": start_utc, "$lt": end_utc},
                }
            )
        )

    async def upsert_episodic_summary(
        self,
        summary: EpisodicSummaryDocument,
    ) -> EpisodicSummaryDocument:
        """Upsert exactly one EpisodicSummary per (user_id, session_id)."""
        validated = validate_atomic_episodic_summary(summary)
        doc = validated.to_mongo_doc()
        key_filter: dict[str, object] = (
            {"user_id": str(validated.user_id), "local_date": validated.local_date}
            if validated.local_date
            else {"user_id": str(validated.user_id), "session_id": str(validated.session_id)}
        )
        await self._db["episodic_summaries"].replace_one(key_filter, doc, upsert=True)
        return validated

    async def get_episodic_summary_for_date(
        self,
        *,
        user_id: UUID,
        local_date: str,
    ) -> EpisodicSummaryDocument | None:
        """Fetch the daily summary for (user_id, local_date)."""
        doc = await self._db["episodic_summaries"].find_one(
            {"user_id": str(user_id), "local_date": local_date}
        )
        return EpisodicSummaryDocument.from_mongo_doc(doc) if doc is not None else None

    async def save_pending_occurrence(
        self,
        record: PendingOccurrenceRecord,
    ) -> PendingOccurrenceRecord:
        """Persist a pending occurrence in pending_occurrences (no embedding field)."""
        payload = record.model_dump(mode="python")
        payload["occurrence_id"] = str(record.occurrence_id)
        payload["user_id"] = str(record.user_id)
        payload["candidate"] = record.candidate.model_dump(mode="json")
        payload["_id"] = str(record.occurrence_id)
        await self._db["pending_occurrences"].replace_one(
            {"_id": str(record.occurrence_id)}, payload, upsert=True
        )
        return record

    async def list_pending_occurrences(self, user_id: UUID) -> list[PendingOccurrenceRecord]:
        """List pending occurrences for user_id ordered by created_at."""
        cursor = (
            self._db["pending_occurrences"].find({"user_id": str(user_id)}).sort("created_at", 1)
        )
        records: list[PendingOccurrenceRecord] = []
        async for doc in cursor:
            cleaned = {k: v for k, v in doc.items() if k != "_id"}
            records.append(PendingOccurrenceRecord.model_validate(cleaned))
        return records

    async def delete_pending_occurrence(self, *, user_id: UUID, occurrence_id: UUID) -> None:
        """Delete a promoted/merged pending occurrence."""
        await self._db["pending_occurrences"].delete_one(
            {"_id": str(occurrence_id), "user_id": str(user_id)}
        )

    async def list_recent_episodic_summaries(
        self,
        *,
        user_id: UUID,
        limit: int = 2,
        within_days: int | None = None,
        now_utc: datetime | None = None,
    ) -> list[EpisodicSummaryDocument]:
        """List recent non-archived episodic summaries."""
        query: dict[str, object] = {"user_id": str(user_id), "is_archived": False}
        if within_days is not None and now_utc is not None:
            query["created_at"] = {"$gte": _ensure_utc(now_utc) - timedelta(days=within_days)}
        cursor = self._db["episodic_summaries"].find(query).sort("created_at", -1).limit(limit)
        docs = await cursor.to_list(length=limit)
        return [EpisodicSummaryDocument.from_mongo_doc(doc) for doc in docs]

    async def save_raw_transcript(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        raw_transcript: str,
        created_at: datetime,
    ) -> None:
        """Persist raw transcript exclusively in session_transcripts (no vector field)."""
        await self._db["session_transcripts"].replace_one(
            {"user_id": str(user_id), "session_id": str(session_id)},
            {
                "_id": str(session_id),
                "user_id": str(user_id),
                "session_id": str(session_id),
                "raw_transcript": raw_transcript,
                "created_at": _ensure_utc(created_at),
            },
            upsert=True,
        )

    async def record_friction_event(
        self,
        event: AffectiveFrictionEvent,
    ) -> AffectiveFrictionEvent:
        """Persist an affective friction event."""
        await self._db["affective_friction_events"].insert_one(
            {
                "_id": str(event.event_id),
                "event_id": str(event.event_id),
                "user_id": str(event.user_id),
                "session_id": str(event.session_id),
                "reason": event.reason,
                "modality": event.modality,
                "created_at": event.created_at,
            }
        )
        return event

    async def count_friction_events_last_days(
        self,
        *,
        user_id: UUID,
        now_utc: datetime,
        days: int = 7,
    ) -> int:
        """Count friction events within trailing `days`."""
        cutoff = _ensure_utc(now_utc) - timedelta(days=days)
        return int(
            await self._db["affective_friction_events"].count_documents(
                {"user_id": str(user_id), "created_at": {"$gte": cutoff}}
            )
        )

    async def record_explicit_choice(
        self,
        *,
        user_id: UUID,
        kind: str,
        created_at: datetime,
        context: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        """Persist an explicit learner choice in explicit_choices."""
        choice_id = str(uuid4())
        record: dict[str, object] = {
            "_id": choice_id,
            "choice_id": choice_id,
            "user_id": str(user_id),
            "kind": kind,
            "created_at": _ensure_utc(created_at),
            "context": dict(context or {}),
        }
        await self._db["explicit_choices"].insert_one(record)
        return {k: v for k, v in record.items() if k != "_id"}

    async def list_explicit_choices(
        self,
        *,
        user_id: UUID,
        kind: str | None = None,
    ) -> list[dict[str, object]]:
        """List explicit choices for user_id ordered by created_at."""
        query: dict[str, object] = {"user_id": str(user_id)}
        if kind is not None:
            query["kind"] = kind
        cursor = self._db["explicit_choices"].find(query).sort("created_at", 1)
        return [{k: v for k, v in doc.items() if k != "_id"} async for doc in cursor]

    async def get_learner_profile(self, user_id: UUID) -> dict[str, object] | None:
        """Return the learner profile document from learner_profiles."""
        doc = await self._db["learner_profiles"].find_one({"_id": str(user_id)})
        if doc is None:
            return None
        return {k: v for k, v in doc.items() if k != "_id"}

    async def upsert_learner_profile(self, user_id: UUID, data: Mapping[str, object]) -> None:
        """Replace the learner profile document in learner_profiles."""
        doc = dict(data)
        doc["_id"] = str(user_id)
        doc["user_id"] = str(user_id)
        await self._db["learner_profiles"].replace_one({"_id": str(user_id)}, doc, upsert=True)

    async def save_noticing_span(self, span: NoticingSpanRecord) -> NoticingSpanRecord:
        """Persist a NoticingSpanRecord for 120s confirmation validation."""
        await self._db["noticing_spans"].replace_one(
            {"user_id": str(span.user_id), "span_id": str(span.span_id)},
            {
                "_id": str(span.span_id),
                "span_id": str(span.span_id),
                "user_id": str(span.user_id),
                "unit_id": str(span.unit_id) if span.unit_id else None,
                "session_id": str(span.session_id) if span.session_id else None,
                "surface_text": span.surface_text,
                "structural_tag": span.structural_tag,
                "presented_at": span.presented_at,
                "activated": span.activated,
                "confirmed_at": span.confirmed_at,
                "confirmed": span.confirmed,
            },
            upsert=True,
        )
        return span

    async def get_noticing_span(
        self,
        user_id: UUID,
        span_id: UUID,
    ) -> NoticingSpanRecord | None:
        """Fetch a NoticingSpanRecord."""
        doc = await self._db["noticing_spans"].find_one(
            {"user_id": str(user_id), "span_id": str(span_id)}
        )
        if doc is None:
            return None
        cleaned = dict(doc)
        cleaned.pop("_id", None)
        return NoticingSpanRecord.model_validate(cleaned)

    async def mark_noticing_confirmed(
        self,
        *,
        user_id: UUID,
        span_id: UUID,
        confirmed_at: datetime,
    ) -> NoticingSpanRecord | None:
        """Mark NoticingSpanRecord as confirmed."""
        doc = await self._db["noticing_spans"].find_one_and_update(
            {"user_id": str(user_id), "span_id": str(span_id)},
            {"$set": {"confirmed": True, "confirmed_at": _ensure_utc(confirmed_at)}},
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        cleaned = dict(doc)
        cleaned.pop("_id", None)
        return NoticingSpanRecord.model_validate(cleaned)

    async def activate_session_noticing_spans(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        now_utc: datetime,
    ) -> list[NoticingSpanRecord]:
        """Idempotently set presented_at=now_utc once when unactivated Block 2 spans open."""
        normalized_now = _ensure_utc(now_utc)
        assert normalized_now is not None
        await self._db["noticing_spans"].update_many(
            {
                "user_id": str(user_id),
                "session_id": str(session_id),
                "confirmed": False,
                "activated": False,
            },
            {"$set": {"activated": True, "presented_at": normalized_now}},
        )
        cursor = self._db["noticing_spans"].find(
            {"user_id": str(user_id), "session_id": str(session_id)}
        )
        docs = await cursor.to_list(length=50)
        results: list[NoticingSpanRecord] = []
        for doc in docs:
            cleaned = dict(doc)
            cleaned.pop("_id", None)
            results.append(NoticingSpanRecord.model_validate(cleaned))
        return results

    async def has_canonical_review_on_date(
        self,
        user_id: UUID,
        unit_id: UUID,
        local_review_date: str,
    ) -> bool:
        """Check whether a canonical FSRS review already exists for local_review_date."""
        existing = await self._db["review_logs"].find_one(
            {
                "user_id": str(user_id),
                "unit_id": str(unit_id),
                "local_review_date": local_review_date,
                "is_canonical_daily_review": True,
            },
            {"_id": 1},
        )
        return existing is not None

    async def save_review_log(self, log: ReviewLogRecord) -> None:
        """Persist a canonical or non-canonical review log entry."""
        doc = log.model_dump(mode="python")
        doc["_id"] = str(log.review_id)
        doc["review_id"] = str(log.review_id)
        doc["user_id"] = str(log.user_id)
        doc["unit_id"] = str(log.unit_id)
        doc["task_measure_type"] = log.task_measure_type.value
        await self._db["review_logs"].insert_one(doc)

    async def list_review_logs(
        self,
        *,
        user_id: UUID,
        unit_id: UUID | None = None,
        since_utc: datetime | None = None,
    ) -> list[ReviewLogRecord]:
        """List review logs matching user/unit/time filters."""
        query: dict[str, object] = {"user_id": str(user_id)}
        if unit_id is not None:
            query["unit_id"] = str(unit_id)
        if since_utc is not None:
            query["reviewed_at"] = {"$gte": _ensure_utc(since_utc)}
        cursor = self._db["review_logs"].find(query).sort("reviewed_at", -1)
        docs = await cursor.to_list(length=None)
        results: list[ReviewLogRecord] = []
        for doc in docs:
            cleaned = dict(doc)
            cleaned.pop("_id", None)
            results.append(ReviewLogRecord.model_validate(cleaned))
        return results

    async def save_session(self, session_doc: dict[str, object]) -> None:
        """Upsert a session document."""
        doc = dict(session_doc)
        doc["_id"] = str(doc["session_id"])
        doc["session_id"] = str(doc["session_id"])
        doc["user_id"] = str(doc["user_id"])
        await self._db["sessions"].replace_one(
            {"_id": doc["_id"], "user_id": doc["user_id"]},
            doc,
            upsert=True,
        )

    async def get_session(
        self,
        user_id: UUID,
        session_id: UUID,
    ) -> dict[str, object] | None:
        """Retrieve a persisted session document."""
        doc = await self._db["sessions"].find_one({"_id": str(session_id), "user_id": str(user_id)})
        if doc is None:
            return None
        cleaned = dict(doc)
        cleaned.pop("_id", None)
        return cleaned

    async def list_recent_sessions(
        self,
        user_id: UUID,
        limit: int = 10,
    ) -> list[dict[str, object]]:
        """List recent sessions sorted newest-first."""
        cursor = (
            self._db["sessions"].find({"user_id": str(user_id)}).sort("created_at", -1).limit(limit)
        )
        docs = await cursor.to_list(length=limit)
        cleaned_docs: list[dict[str, object]] = []
        for doc in docs:
            cleaned = dict(doc)
            cleaned.pop("_id", None)
            cleaned_docs.append(cleaned)
        return cleaned_docs

    async def get_gamification(self, user_id: UUID) -> dict[str, object] | None:
        """Retrieve user gamification record."""
        doc = await self._db["user_gamification"].find_one({"user_id": str(user_id)})
        if doc is None:
            return None
        cleaned = dict(doc)
        cleaned.pop("_id", None)
        return cleaned

    async def upsert_gamification(
        self,
        user_id: UUID,
        data: dict[str, object],
    ) -> None:
        """Upsert user gamification record."""
        doc = dict(data)
        doc["user_id"] = str(user_id)
        await self._db["user_gamification"].replace_one(
            {"user_id": str(user_id)},
            doc,
            upsert=True,
        )

    async def get_user_profile(self, user_id: UUID) -> dict[str, object] | None:
        """Retrieve user profile document."""
        doc = await self._db["users"].find_one({"_id": str(user_id)})
        if doc is None:
            return None
        cleaned = dict(doc)
        cleaned.pop("_id", None)
        return cleaned

    async def upsert_user_profile(
        self,
        user_id: UUID,
        data: dict[str, object],
    ) -> None:
        """Upsert user profile document."""
        doc = dict(data)
        doc["_id"] = str(user_id)
        doc["user_id"] = str(user_id)
        await self._db["users"].replace_one({"_id": str(user_id)}, doc, upsert=True)

    async def get_user_by_username_normalized(
        self,
        username_normalized: str,
    ) -> dict[str, object] | None:
        """Retrieve user profile document by normalized username."""
        doc = await self._db["users"].find_one({"username_normalized": username_normalized})
        if doc is None:
            return None
        cleaned = dict(doc)
        cleaned.pop("_id", None)
        return cleaned

    async def save_cefr_assessment(self, assessment_doc: dict[str, object]) -> None:
        """Persist a CEFR assessment document in cefr_assessments."""
        doc = dict(assessment_doc)
        assessment_id_str = str(doc["assessment_id"])
        user_id_str = str(doc["user_id"])
        doc["_id"] = assessment_id_str
        doc["assessment_id"] = assessment_id_str
        doc["user_id"] = user_id_str
        raw_assessed = doc.get("assessed_at")
        if isinstance(raw_assessed, datetime):
            doc["assessed_at"] = _ensure_utc(raw_assessed)
        raw_created = doc.get("created_at")
        if isinstance(raw_created, datetime):
            doc["created_at"] = _ensure_utc(raw_created)
        await self._db["cefr_assessments"].replace_one(
            {"_id": assessment_id_str, "user_id": user_id_str},
            doc,
            upsert=True,
        )

    async def get_latest_cefr_assessment(self, user_id: UUID) -> dict[str, object] | None:
        """Retrieve the most recent CEFR assessment ordered by assessed_at descending."""
        items = await self.list_cefr_assessments(user_id, limit=1)
        return items[0] if items else None

    async def list_cefr_assessments(
        self,
        user_id: UUID,
        limit: int = 10,
    ) -> list[dict[str, object]]:
        """List persisted CEFR assessments for user_id ordered newest-first."""
        if limit <= 0:
            return []
        cursor = (
            self._db["cefr_assessments"]
            .find({"user_id": str(user_id)})
            .sort([("assessed_at", -1), ("created_at", -1), ("_id", -1)])
            .limit(limit)
        )
        docs = await cursor.to_list(length=limit)
        cleaned_docs: list[dict[str, object]] = []
        for doc in docs:
            cleaned = dict(doc)
            cleaned.pop("_id", None)
            cleaned_docs.append(cleaned)
        return cleaned_docs

    async def reset_all_user_data(self) -> dict[str, int]:
        """Delete all documents across all 10 user-scoped MongoDB collections."""
        deleted_counts: dict[str, int] = {}
        for collection_name in _ALL_USER_COLLECTIONS:
            result = await self._db[collection_name].delete_many({})
            deleted_counts[collection_name] = int(result.deleted_count)
        return deleted_counts
