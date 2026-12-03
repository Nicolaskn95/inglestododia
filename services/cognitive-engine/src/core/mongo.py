"""MongoDB AsyncMongoClient lifecycle manager and idempotent default-user seed data."""

from __future__ import annotations

import logging
from datetime import timedelta
from uuid import NAMESPACE_DNS, UUID, uuid5

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from core.clock import ClockPort, SystemClock
from core.config import Settings
from core.embeddings import DeterministicHashEmbeddingProvider, EmbeddingPort
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage
from features.memory_rag.repository import MemoryRAGRepositoryPort, MongoVectorRAGRepository
from features.memory_rag.schemas import LearningUnitDocument, SalienceLevel, UnitType
from features.session_orch.gamification import DEFAULT_DAILY_GOAL_XP, local_date_str

logger = logging.getLogger(__name__)


class MongoDatabaseManager:
    """Manages native pymongo AsyncMongoClient connection lifecycle."""

    def __init__(self, settings: Settings) -> None:
        self._settings: Settings = settings
        self._client: AsyncMongoClient[dict[str, object]] | None = None

    @property
    def client(self) -> AsyncMongoClient[dict[str, object]]:
        """Return active AsyncMongoClient or raise if not connected."""
        if self._client is None:
            raise RuntimeError("MongoDatabaseManager is not connected. Call connect() first.")
        return self._client

    @property
    def db(self) -> AsyncDatabase[dict[str, object]]:
        """Return configured AsyncDatabase handle."""
        return self.client[self._settings.mongodb_db_name]

    def connect(self) -> None:
        """Initialize the native AsyncMongoClient pool."""
        if self._client is None:
            self._client = AsyncMongoClient(
                self._settings.mongodb_uri,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
            )

    async def ping(self) -> bool:
        """Verify MongoDB reachability using the admin ping command."""
        if self._client is None:
            self.connect()
        try:
            result = await self.client.admin.command("ping")
            return bool(result.get("ok"))
        except PyMongoError as exc:
            logger.warning("MongoDB ping failed: %s", exc)
            return False

    async def close(self) -> None:
        """Close the underlying AsyncMongoClient cleanly."""
        if self._client is not None:
            await self._client.close()
            self._client = None


def _seed_uuid(label: str) -> UUID:
    return uuid5(NAMESPACE_DNS, f"inglestododia.seed.{label}")


_SEED_CONSOLIDATED_CHUNKS: tuple[tuple[str, str, str, str], ...] = (
    (
        "walk someone through",
        "walk + person + through + system/process",
        "Let me walk you through how our event pipeline handles backpressure.",
        "B2",
    ),
    (
        "weigh the trade-offs",
        "weigh + the trade-offs + between X and Y",
        "We had to weigh the trade-offs between strict consistency and low latency.",
        "C1",
    ),
    (
        "narrow down the root cause",
        "narrow down + the root cause + of + incident",
        "Observability traces helped us narrow down the root cause within ten minutes.",
        "B2",
    ),
    (
        "align stakeholders early",
        "align + stakeholders + around/on + goal",
        "Aligning stakeholders early prevented last-minute scope changes before launch.",
        "C1",
    ),
    (
        "take ownership of",
        "take ownership of + deliverable/problem",
        "I decided to take ownership of the migration checklist after the outage.",
        "B2",
    ),
    (
        "push back constructively",
        "push back + on + timeline/requirement",
        "Sometimes you need to push back constructively when a deadline risks quality.",
        "C1",
    ),
    (
        "roll out in phases",
        "roll out + feature + in phases",
        "We rolled out the new billing engine in phases to minimize customer risk.",
        "B2",
    ),
    (
        "fall back on",
        "fall back on + contingency/mechanism",
        "If the external model times out, our workers fall back on cached templates.",
        "B2",
    ),
    (
        "bridge the gap between",
        "bridge the gap between + team A + and + team B",
        "Clear written proposals help bridge the gap between product and engineering.",
        "B2",
    ),
    (
        "cut down on",
        "cut down on + latency/overhead/noise",
        "Batching telemetry writes allowed us to cut down on database contention.",
        "B2",
    ),
    (
        "keep track of",
        "keep track of + metrics/action items",
        "I keep track of every architectural decision in a lightweight ADR folder.",
        "B2",
    ),
    (
        "come up with a workaround",
        "come up with + a workaround + for + constraint",
        "Our team came up with a temporary workaround while waiting for the patch.",
        "B2",
    ),
    (
        "from a scalability standpoint",
        "from a + noun + standpoint",
        "From a scalability standpoint, stateless workers simplified horizontal scaling.",
        "C1",
    ),
    (
        "strike a balance between",
        "strike a balance between + X + and + Y",
        "Effective leaders strike a balance between shipping fast and keeping code clean.",
        "C1",
    ),
)

_SEED_CONSOLIDATED_PROCEDURAL_ERRORS: tuple[tuple[ErrorCategory, str, str, str, str], ...] = (
    (
        ErrorCategory.CONDITIONAL_MODALITY,
        "If I would have more time, I would refactor it.",
        "If I had more time, I would refactor it.",
        "Second conditional uses past simple in the if-clause without 'would'.",
        "Use past simple in the hypothetical if-clause and 'would' only in the result clause.",
    ),
    (
        ErrorCategory.SYNTAX_ORDER,
        "Always I check the logs before deploying.",
        "I always check the logs before deploying.",
        "Frequency adverbs precede the main lexical verb in standard English.",
        "Place frequency adverbs like 'always' between the subject and main verb.",
    ),
    (
        ErrorCategory.SUBJECT_VERB_AGREEMENT,
        "The list of failing services are growing fast.",
        "The list of failing services is growing fast.",
        "The verb agrees with the head noun 'list', not the plural object of 'of'.",
        "Match the singular head noun 'list' with the singular verb 'is'.",
    ),
)

_SEED_ACTIVE_ERROR_NODES: tuple[
    tuple[ErrorCategory, str, str, str, str, SalienceLevel, float], ...
] = (
    (
        ErrorCategory.VERB_TENSE,
        "I work with distributed systems since 2023.",
        "I have worked with distributed systems since 2023.",
        "Present perfect connects an action starting in the past ('since') to the present.",
        "Use present perfect 'have worked' with 'since 2023' for actions still continuing now.",
        SalienceLevel.CONTRACTED,
        6.2,
    ),
    (
        ErrorCategory.PREPOSITION,
        "I am responsible of the production deployment pipeline.",
        "I am responsible for the production deployment pipeline.",
        "The adjective 'responsible' collocates with the preposition 'for', not 'of'.",
        "Pair 'responsible' with 'for' rather than translating directly from Portuguese.",
        SalienceLevel.SALIENT,
        5.8,
    ),
    (
        ErrorCategory.LEXICAL_COLLOCATION,
        "We decided to make a meeting with the product team.",
        "We decided to schedule a meeting with the product team.",
        "Use 'schedule' or 'hold' with 'meeting' instead of 'make'.",
        "In professional English, you schedule or hold a meeting rather than make one.",
        SalienceLevel.SALIENT,
        5.5,
    ),
)


async def seed_default_local_user(
    target: MemoryRAGRepositoryPort | AsyncDatabase[dict[str, object]],
    *,
    user_id: UUID,
    cefr_band: str = "B2",
    user_timezone: str = "America/Sao_Paulo",
    embedding_provider: EmbeddingPort | None = None,
    clock: ClockPort | None = None,
) -> dict[str, int]:
    """Idempotently populate local user profile, gamification, and 20 realistic initial units.

    Creates 17 consolidated units (R >= 0.90) and 3 active due ErrorNodes (R < 0.90)
    across 3 distinct grammatical categories so the home dashboard and i+1 session
    bootstrap immediately operate at full 17:3 fidelity on first boot.
    """
    repo: MemoryRAGRepositoryPort = (
        MongoVectorRAGRepository(target) if isinstance(target, AsyncDatabase) else target
    )
    embedder: EmbeddingPort = embedding_provider or DeterministicHashEmbeddingProvider()
    active_clock: ClockPort = clock or SystemClock()
    now_utc = active_clock.now_utc()

    existing_profile = await repo.get_user_profile(user_id)
    if existing_profile is None:
        await repo.upsert_user_profile(
            user_id,
            {
                "user_id": str(user_id),
                "cefr_band": cefr_band,
                "timezone": user_timezone,
                "created_at": now_utc,
            },
        )

    existing_gamification = await repo.get_gamification(user_id)
    if existing_gamification is None:
        yesterday_local = local_date_str(now_utc - timedelta(days=1), user_timezone)
        await repo.upsert_gamification(
            user_id,
            {
                "user_id": str(user_id),
                "current_streak_days": 4,
                "longest_streak_days": 7,
                "total_xp": 320,
                "daily_xp_today": 0,
                "daily_goal_xp": DEFAULT_DAILY_GOAL_XP,
                "completed_today": False,
                "last_active_local_date": yesterday_local,
            },
        )

    existing_units = await repo.list_learning_units(user_id)
    if existing_units:
        return {"seeded_consolidated": 0, "seeded_active_errors": 0}

    units_to_insert: list[LearningUnitDocument] = []
    embedding_texts: list[str] = []

    # 14 consolidated ActiveChunks (retrievability >= 0.99, procedural)
    for idx, (chunk_text, frame, anchor, band) in enumerate(_SEED_CONSOLIDATED_CHUNKS, start=1):
        emb_text = f"[chunk:{band}] {chunk_text} | frame: {frame} | anchor: {anchor}"
        embedding_texts.append(emb_text)
        units_to_insert.append(
            LearningUnitDocument(
                unit_id=_seed_uuid(f"chunk.{idx}"),
                user_id=user_id,
                unit_type=UnitType.ACTIVE_CHUNK,
                cefr_band=band,
                origin_mode="daily_learning",
                canonical_text=chunk_text,
                syntactic_frame=frame,
                user_anchor_sentence=anchor,
                salience_level=SalienceLevel.SALIENT,
                noticed=True,
                feedback_state=None,
                memory_stage=MemoryStage.PROCEDURAL,
                spontaneous_fr_successes=2,
                consecutive_clean_reviews=4,
                fsrs=FSRSCardState(
                    due_at=now_utc + timedelta(days=20 + idx),
                    stability=32.0 + float(idx),
                    difficulty=4.2,
                    elapsed_days=7.0,
                    scheduled_days=28.0,
                    reps=4,
                    lapses=0,
                    fsrs_state=2,
                    step=None,
                    last_review_at=now_utc - timedelta(hours=12),
                    target_reached=False,
                ),
                embedding_text=emb_text,
                embedding=[],
                created_at=now_utc - timedelta(days=30),
                updated_at=now_utc - timedelta(hours=12),
                last_used_at=now_utc - timedelta(hours=12),
            )
        )

    # 3 consolidated procedural ErrorNodes (total consolidated = 17)
    for idx, (category, orig, target_corr, rule, expl) in enumerate(
        _SEED_CONSOLIDATED_PROCEDURAL_ERRORS, start=1
    ):
        emb_text = f"[{category.value}] gap: {orig} | target: {rule} | anchor: {target_corr}"
        embedding_texts.append(emb_text)
        units_to_insert.append(
            LearningUnitDocument(
                unit_id=_seed_uuid(f"proc_error.{idx}"),
                user_id=user_id,
                unit_type=UnitType.ERROR_NODE,
                cefr_band=cefr_band,
                origin_mode="interview_prep",
                canonical_text=orig,
                original_span=orig,
                target_correction=target_corr,
                abstract_rule=rule,
                contrastive_explanation=expl,
                user_anchor_sentence=target_corr,
                error_category=category,
                salience_level=SalienceLevel.SALIENT,
                noticed=True,
                feedback_state=FeedbackState.RESOLVED,
                attempt_count=1,
                self_repaired=True,
                occurrence_count=1,
                context_examples=[orig],
                memory_stage=MemoryStage.PROCEDURAL,
                spontaneous_fr_successes=2,
                consecutive_clean_reviews=4,
                fsrs=FSRSCardState(
                    due_at=now_utc + timedelta(days=24 + idx),
                    stability=28.0 + float(idx * 2),
                    difficulty=4.6,
                    elapsed_days=10.0,
                    scheduled_days=28.0,
                    reps=4,
                    lapses=0,
                    fsrs_state=2,
                    step=None,
                    last_review_at=now_utc - timedelta(hours=12),
                    target_reached=False,
                ),
                embedding_text=emb_text,
                embedding=[],
                created_at=now_utc - timedelta(days=35),
                updated_at=now_utc - timedelta(hours=12),
                last_used_at=now_utc - timedelta(hours=12),
            )
        )

    # 3 active due ErrorNodes (R ≈ 0.825 < 0.90) in 3 distinct error categories
    for idx, (category, orig, target_corr, rule, expl, salience, diff) in enumerate(
        _SEED_ACTIVE_ERROR_NODES, start=1
    ):
        emb_text = f"[{category.value}] gap: {orig} | target: {rule} | anchor: {target_corr}"
        embedding_texts.append(emb_text)
        units_to_insert.append(
            LearningUnitDocument(
                unit_id=_seed_uuid(f"active_error.{idx}"),
                user_id=user_id,
                unit_type=UnitType.ERROR_NODE,
                cefr_band=cefr_band,
                origin_mode="interview_prep",
                canonical_text=orig,
                original_span=orig,
                target_correction=target_corr,
                abstract_rule=rule,
                contrastive_explanation=expl,
                error_category=category,
                salience_level=salience,
                noticed=True,
                feedback_state=FeedbackState.DETECTED,
                attempt_count=0,
                occurrence_count=2,
                context_examples=[orig],
                memory_stage=MemoryStage.DECLARATIVE,
                spontaneous_fr_successes=0,
                consecutive_clean_reviews=0,
                fsrs=FSRSCardState(
                    due_at=now_utc - timedelta(days=2),
                    stability=2.5,
                    difficulty=diff,
                    elapsed_days=3.0,
                    scheduled_days=3.0,
                    reps=2,
                    lapses=0,
                    fsrs_state=2,
                    step=None,
                    last_review_at=now_utc - timedelta(days=5),
                    target_reached=False,
                ),
                embedding_text=emb_text,
                embedding=[],
                created_at=now_utc - timedelta(days=10),
                updated_at=now_utc - timedelta(days=5),
            )
        )

    embeddings = await embedder.embed_texts(embedding_texts)
    for unit, vector in zip(units_to_insert, embeddings, strict=True):
        await repo.upsert_learning_unit(unit.model_copy(update={"embedding": vector}))

    return {
        "seeded_consolidated": len(_SEED_CONSOLIDATED_CHUNKS)
        + len(_SEED_CONSOLIDATED_PROCEDURAL_ERRORS),
        "seeded_active_errors": len(_SEED_ACTIVE_ERROR_NODES),
    }
