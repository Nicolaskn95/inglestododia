"""Music immersion repository port with InMemory and MongoDB implementations."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from pymongo.asynchronous.database import AsyncDatabase

from features.music_immersion.schemas import (
    MusicAttemptRecord,
    MusicExcerptRecord,
    MusicTrackRecord,
)


class MusicRepositoryPort(Protocol):
    """Persistence contract for curated tracks, 6-15s excerpts, and user attempts."""

    async def upsert_track(self, track: MusicTrackRecord) -> MusicTrackRecord:
        """Insert or update a MusicTrackRecord keyed by track_id."""
        ...

    async def get_track_by_video_id(self, video_id: str) -> MusicTrackRecord | None:
        """Fetch a track by YouTube video_id if curated already."""
        ...

    async def get_track(self, track_id: UUID) -> MusicTrackRecord | None:
        """Fetch a track by track_id."""
        ...

    async def list_tracks(self) -> list[MusicTrackRecord]:
        """List curated tracks ordered newest-first (with seed tracks included)."""
        ...

    async def upsert_excerpt(self, excerpt: MusicExcerptRecord) -> MusicExcerptRecord:
        """Insert or update a curated MusicExcerptRecord."""
        ...

    async def get_excerpt(self, excerpt_id: UUID) -> MusicExcerptRecord | None:
        """Fetch a curated excerpt by excerpt_id."""
        ...

    async def list_excerpts_for_track(self, track_id: UUID) -> list[MusicExcerptRecord]:
        """List excerpts belonging to track_id ordered by startSeconds."""
        ...

    async def upsert_attempt(self, attempt: MusicAttemptRecord) -> MusicAttemptRecord:
        """Save or update a learner's attempt record for (user_id, excerpt_id)."""
        ...

    async def get_attempt(
        self,
        user_id: UUID,
        excerpt_id: UUID,
    ) -> MusicAttemptRecord | None:
        """Return a user's attempt for excerpt_id if it exists."""
        ...

    async def list_attempts_for_user(self, user_id: UUID) -> list[MusicAttemptRecord]:
        """Return all music challenge attempts belonging strictly to user_id."""
        ...


class InMemoryMusicRepository:
    """Thread-safe/deterministic in-memory music store used in offline tests."""

    def __init__(self) -> None:
        self._tracks: dict[UUID, MusicTrackRecord] = {}
        self._excerpts: dict[UUID, MusicExcerptRecord] = {}
        self._attempts: dict[tuple[UUID, UUID], MusicAttemptRecord] = {}

    async def upsert_track(self, track: MusicTrackRecord) -> MusicTrackRecord:
        """Store track by track_id (replacing existing entry with same video_id if needed)."""
        for existing_id, existing in list(self._tracks.items()):
            if existing.video_id == track.video_id and existing_id != track.track_id:
                del self._tracks[existing_id]
        stored = track.model_copy(deep=True)
        self._tracks[stored.track_id] = stored
        return stored.model_copy(deep=True)

    async def get_track_by_video_id(self, video_id: str) -> MusicTrackRecord | None:
        """Return track matching video_id if present."""
        for track in self._tracks.values():
            if track.video_id == video_id:
                return track.model_copy(deep=True)
        return None

    async def get_track(self, track_id: UUID) -> MusicTrackRecord | None:
        """Return track by track_id if present."""
        found = self._tracks.get(track_id)
        return found.model_copy(deep=True) if found else None

    async def list_tracks(self) -> list[MusicTrackRecord]:
        """List all tracks sorted by created_at descending."""
        items = sorted(self._tracks.values(), key=lambda t: t.created_at, reverse=True)
        return [item.model_copy(deep=True) for item in items]

    async def upsert_excerpt(self, excerpt: MusicExcerptRecord) -> MusicExcerptRecord:
        """Store excerpt keyed by excerpt_id."""
        stored = excerpt.model_copy(deep=True)
        self._excerpts[stored.excerpt_id] = stored
        return stored.model_copy(deep=True)

    async def get_excerpt(self, excerpt_id: UUID) -> MusicExcerptRecord | None:
        """Return excerpt matching excerpt_id."""
        found = self._excerpts.get(excerpt_id)
        return found.model_copy(deep=True) if found else None

    async def list_excerpts_for_track(self, track_id: UUID) -> list[MusicExcerptRecord]:
        """Return excerpts for track_id sorted by startSeconds."""
        items = [ex for ex in self._excerpts.values() if ex.track_id == track_id]
        items.sort(key=lambda item: item.startSeconds)
        return [item.model_copy(deep=True) for item in items]

    async def upsert_attempt(self, attempt: MusicAttemptRecord) -> MusicAttemptRecord:
        """Save user attempt keyed by (user_id, excerpt_id)."""
        stored = attempt.model_copy(deep=True)
        self._attempts[(stored.user_id, stored.excerpt_id)] = stored
        return stored.model_copy(deep=True)

    async def get_attempt(
        self,
        user_id: UUID,
        excerpt_id: UUID,
    ) -> MusicAttemptRecord | None:
        """Fetch user attempt if present."""
        found = self._attempts.get((user_id, excerpt_id))
        return found.model_copy(deep=True) if found else None

    async def list_attempts_for_user(self, user_id: UUID) -> list[MusicAttemptRecord]:
        """List all attempts owned by user_id."""
        return [
            attempt.model_copy(deep=True)
            for (uid, _eid), attempt in self._attempts.items()
            if uid == user_id
        ]


class MongoMusicRepository:
    """Async MongoDB repository backing music_tracks, music_excerpts, and music_attempts."""

    def __init__(self, db: AsyncDatabase[dict[str, object]]) -> None:
        self._db: AsyncDatabase[dict[str, object]] = db

    async def upsert_track(self, track: MusicTrackRecord) -> MusicTrackRecord:
        """Idempotently persist MusicTrackRecord keyed by video_id."""
        payload = track.model_dump(mode="json")
        payload["_id"] = str(track.track_id)
        await self._db["music_tracks"].replace_one(
            {"video_id": track.video_id},
            payload,
            upsert=True,
        )
        return track

    async def get_track_by_video_id(self, video_id: str) -> MusicTrackRecord | None:
        """Lookup track by video_id."""
        doc = await self._db["music_tracks"].find_one({"video_id": video_id})
        if doc is None:
            return None
        cleaned = {k: v for k, v in doc.items() if k != "_id"}
        return MusicTrackRecord.model_validate(cleaned)

    async def get_track(self, track_id: UUID) -> MusicTrackRecord | None:
        """Lookup track by track_id."""
        doc = await self._db["music_tracks"].find_one({"track_id": str(track_id)})
        if doc is None:
            return None
        cleaned = {k: v for k, v in doc.items() if k != "_id"}
        return MusicTrackRecord.model_validate(cleaned)

    async def list_tracks(self) -> list[MusicTrackRecord]:
        """Return tracks ordered newest-first."""
        cursor = self._db["music_tracks"].find({}).sort("created_at", -1)
        docs = await cursor.to_list(length=100)
        return [
            MusicTrackRecord.model_validate({k: v for k, v in doc.items() if k != "_id"})
            for doc in docs
        ]

    async def upsert_excerpt(self, excerpt: MusicExcerptRecord) -> MusicExcerptRecord:
        """Idempotently persist MusicExcerptRecord keyed by excerpt_id."""
        payload = excerpt.model_dump(mode="json")
        payload["_id"] = str(excerpt.excerpt_id)
        await self._db["music_excerpts"].replace_one(
            {"excerpt_id": str(excerpt.excerpt_id)},
            payload,
            upsert=True,
        )
        return excerpt

    async def get_excerpt(self, excerpt_id: UUID) -> MusicExcerptRecord | None:
        """Lookup excerpt by excerpt_id."""
        doc = await self._db["music_excerpts"].find_one({"excerpt_id": str(excerpt_id)})
        if doc is None:
            return None
        cleaned = {k: v for k, v in doc.items() if k != "_id"}
        return MusicExcerptRecord.model_validate(cleaned)

    async def list_excerpts_for_track(self, track_id: UUID) -> list[MusicExcerptRecord]:
        """List excerpts for track_id sorted by startSeconds ascending."""
        cursor = (
            self._db["music_excerpts"].find({"track_id": str(track_id)}).sort("startSeconds", 1)
        )
        docs = await cursor.to_list(length=50)
        return [
            MusicExcerptRecord.model_validate({k: v for k, v in doc.items() if k != "_id"})
            for doc in docs
        ]

    async def upsert_attempt(self, attempt: MusicAttemptRecord) -> MusicAttemptRecord:
        """Idempotently store user attempt keyed by (user_id, excerpt_id)."""
        payload = attempt.model_dump(mode="json")
        payload["_id"] = f"{attempt.user_id}:{attempt.excerpt_id}"
        await self._db["music_attempts"].replace_one(
            {"user_id": str(attempt.user_id), "excerpt_id": str(attempt.excerpt_id)},
            payload,
            upsert=True,
        )
        return attempt

    async def get_attempt(
        self,
        user_id: UUID,
        excerpt_id: UUID,
    ) -> MusicAttemptRecord | None:
        """Fetch user attempt for excerpt_id."""
        doc = await self._db["music_attempts"].find_one(
            {"user_id": str(user_id), "excerpt_id": str(excerpt_id)}
        )
        if doc is None:
            return None
        cleaned = {k: v for k, v in doc.items() if k != "_id"}
        return MusicAttemptRecord.model_validate(cleaned)

    async def list_attempts_for_user(self, user_id: UUID) -> list[MusicAttemptRecord]:
        """List all attempts owned strictly by user_id."""
        cursor = self._db["music_attempts"].find({"user_id": str(user_id)})
        docs = await cursor.to_list(length=500)
        return [
            MusicAttemptRecord.model_validate({k: v for k, v in doc.items() if k != "_id"})
            for doc in docs
        ]
