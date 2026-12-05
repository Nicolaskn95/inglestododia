"""MongoDB Atlas Vector Search and B-Tree index definitions and idempotent provisioning."""

from __future__ import annotations

import contextlib
import logging

from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import OperationFailure, PyMongoError
from pymongo.operations import SearchIndexModel

logger = logging.getLogger(__name__)

LEARNING_UNITS_VECTOR_INDEX: dict[str, object] = {
    "name": "learning_units_vector_idx",
    "type": "vectorSearch",
    "definition": {
        "fields": [
            {"type": "vector", "path": "embedding", "numDimensions": 768, "similarity": "cosine"},
            {"type": "filter", "path": "user_id"},
            {"type": "filter", "path": "unit_type"},
            {"type": "filter", "path": "noticed"},
            {"type": "filter", "path": "feedback_state"},
            {"type": "filter", "path": "memory_stage"},
            {"type": "filter", "path": "target_reached"},
            {"type": "filter", "path": "error_category"},
        ]
    },
}

EPISODIC_SUMMARIES_VECTOR_INDEX: dict[str, object] = {
    "name": "episodic_summaries_vector_idx",
    "type": "vectorSearch",
    "definition": {
        "fields": [
            {"type": "vector", "path": "embedding", "numDimensions": 768, "similarity": "cosine"},
            {"type": "filter", "path": "user_id"},
            {"type": "filter", "path": "is_archived"},
            {"type": "filter", "path": "modality"},
        ]
    },
}

LEARNING_UNITS_BTREE_INDEX: list[tuple[str, int]] = [
    ("user_id", 1),
    ("unit_type", 1),
    ("feedback_state", 1),
    ("fsrs.target_reached", 1),
    ("fsrs.due_at", 1),
]


def vector_score_to_cosine(score: float) -> float:
    """Convert MongoDB $vectorSearch cosine score in [0, 1] back to exact cosine in [-1, 1]."""
    return 2.0 * score - 1.0


async def _ensure_collection_exists(
    db: AsyncDatabase[dict[str, object]], collection_name: str
) -> None:
    existing = await db.list_collection_names()
    if collection_name not in existing:
        with contextlib.suppress(OperationFailure):
            await db.create_collection(collection_name)


async def _ensure_vector_search_index(
    db: AsyncDatabase[dict[str, object]],
    collection_name: str,
    index_spec: dict[str, object],
) -> None:
    await _ensure_collection_exists(db, collection_name)
    collection = db[collection_name]
    index_name = str(index_spec["name"])
    definition = index_spec["definition"]
    index_type = str(index_spec["type"])

    existing_names: set[str] = set()
    async with await collection.list_search_indexes() as cursor:
        async for doc in cursor:
            name = doc.get("name")
            if isinstance(name, str):
                existing_names.add(name)

    if index_name not in existing_names:
        model = SearchIndexModel(
            definition=definition,  # type: ignore[arg-type]
            name=index_name,
            type=index_type,
        )
        await collection.create_search_index(model=model)


async def ensure_indexes(db: AsyncDatabase[dict[str, object]]) -> bool:
    """Idempotently provision B-Tree and Atlas Vector Search indexes.

    Returns True when both B-Tree and Atlas Vector Search indexes succeed,
    or False if Atlas Search (mongot) is not ready yet.
    """
    await db["learning_units"].create_index(
        LEARNING_UNITS_BTREE_INDEX,
        name="learning_units_fsrs_lookup_idx",
    )
    await db["learning_units"].create_index(
        [("user_id", 1), ("unit_type", 1), ("error_category", 1)],
        name="learning_units_category_idx",
    )
    await db["review_logs"].create_index(
        [("user_id", 1), ("unit_id", 1), ("local_review_date", 1)],
        name="review_logs_daily_idempotency_idx",
    )
    await db["review_logs"].create_index(
        [("user_id", 1), ("reviewed_at", -1)],
        name="review_logs_recent_idx",
    )
    await db["episodic_summaries"].create_index(
        [("user_id", 1), ("session_id", 1)],
        name="episodic_summaries_unique_session_idx",
        unique=True,
    )
    # v2: exactly one EpisodicSummary per user per local civil day (model p20, p28).
    await db["episodic_summaries"].create_index(
        [("user_id", 1), ("local_date", 1)],
        name="episodic_summaries_unique_daily_idx",
        unique=True,
        partialFilterExpression={"local_date": {"$type": "string"}},
    )
    await db["pending_occurrences"].create_index(
        [("user_id", 1), ("created_at", 1)],
        name="pending_occurrences_lookup_idx",
    )
    await db["episodic_summaries"].create_index(
        [("user_id", 1), ("is_archived", 1), ("created_at", -1)],
        name="episodic_summaries_recent_idx",
    )
    await db["sessions"].create_index(
        [("user_id", 1), ("created_at", -1)],
        name="sessions_recent_idx",
    )
    await db["affective_friction_events"].create_index(
        [("user_id", 1), ("created_at", -1)],
        name="affective_friction_recent_idx",
    )
    await db["explicit_choices"].create_index(
        [("user_id", 1), ("kind", 1), ("created_at", -1)],
        name="explicit_choices_lookup_idx",
    )
    await db["noticing_spans"].create_index(
        [("user_id", 1), ("span_id", 1)],
        name="noticing_spans_lookup_idx",
        unique=True,
    )
    await db["user_gamification"].create_index(
        [("user_id", 1)],
        name="user_gamification_unique_user_idx",
        unique=True,
    )
    await db["users"].create_index(
        [("username_normalized", 1)],
        name="users_username_normalized_unique_idx",
        unique=True,
        partialFilterExpression={"username_normalized": {"$type": "string"}},
    )
    await db["cefr_assessments"].create_index(
        [("user_id", 1), ("assessed_at", -1)],
        name="cefr_assessments_user_recent_idx",
    )
    await db["music_tracks"].create_index(
        [("video_id", 1)],
        name="music_tracks_video_id_unique_idx",
        unique=True,
    )
    await db["music_tracks"].create_index(
        [("created_at", -1)],
        name="music_tracks_recent_idx",
    )
    await db["music_excerpts"].create_index(
        [("excerpt_id", 1)],
        name="music_excerpts_id_unique_idx",
        unique=True,
    )
    await db["music_excerpts"].create_index(
        [("track_id", 1), ("startSeconds", 1)],
        name="music_excerpts_track_time_idx",
    )
    await db["music_attempts"].create_index(
        [("user_id", 1), ("excerpt_id", 1)],
        name="music_attempts_user_excerpt_unique_idx",
        unique=True,
    )

    try:
        await _ensure_vector_search_index(db, "learning_units", LEARNING_UNITS_VECTOR_INDEX)
        await _ensure_vector_search_index(db, "episodic_summaries", EPISODIC_SUMMARIES_VECTOR_INDEX)
        return True
    except (OperationFailure, PyMongoError) as exc:
        logger.warning(
            "Atlas Vector Search indexes are not ready yet (falling back gracefully): %s",
            exc,
        )
        return False
