"""Pydantic v2 contracts for YouTube/LRC ingestion, Detective challenges, and REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from features.music_immersion.prompts import (
    CuratedMusicExcerptDTO,
    DetectiveChallengeDTO,
    LrcLineDTO,
    MusicCurationOutput,
    MusicRegisterType,
    MusicTargetDTO,
    MusicTargetType,
    SpokenToStandardDTO,
)
from features.session_orch.schemas import GamificationSnapshot

MusicTrackSource = Literal["seed_catalog", "youtube_api", "manual"]

__all__ = [
    "CuratedMusicExcerptDTO",
    "DetectiveChallengeDTO",
    "LrcLineDTO",
    "MusicAttemptRecord",
    "MusicAttemptRequest",
    "MusicAttemptResponse",
    "MusicCatalogResponse",
    "MusicCurateRequest",
    "MusicCurateResponse",
    "MusicCurationOutput",
    "MusicExcerptRecord",
    "MusicExcerptViewDTO",
    "MusicPracticeRequest",
    "MusicPracticeResponse",
    "MusicRegisterType",
    "MusicSearchCandidateDTO",
    "MusicSearchRequest",
    "MusicSearchResponse",
    "MusicTargetDTO",
    "MusicTargetType",
    "MusicTrackRecord",
    "MusicTrackSource",
    "MusicTrackWithExcerptsDTO",
    "PublicDetectiveChallengeDTO",
    "SpokenToStandardDTO",
]


class PublicDetectiveChallengeDTO(BaseModel):
    """Learner-facing challenge hiding correctIndex and clues until an attempt is submitted."""

    model_config = ConfigDict(extra="forbid")

    question: str
    options: list[str] = Field(min_length=3, max_length=3)
    correctIndex: int | None = None
    contextClue: str | None = None
    formNote: str | None = None


class MusicTrackRecord(BaseModel):
    """Persisted track metadata in MongoDB music_tracks."""

    model_config = ConfigDict(extra="forbid")

    track_id: UUID = Field(default_factory=uuid4)
    video_id: str = Field(min_length=5, max_length=32)
    title: str
    artist: str
    channel_title: str = ""
    thumbnail_url: str = ""
    duration_seconds: int = Field(ge=0, default=0)
    embeddable: bool = True
    cefr_band: str = "B1"
    audio_offset_sec: float = 0.0
    source: MusicTrackSource = "seed_catalog"
    created_at: datetime


class MusicExcerptRecord(BaseModel):
    """Persisted challenge excerpt in MongoDB music_excerpts."""

    model_config = ConfigDict(extra="forbid")

    excerpt_id: UUID = Field(default_factory=uuid4)
    track_id: UUID
    video_id: str
    cefr_band: str = "B1"
    startSeconds: float = Field(ge=0.0)
    endSeconds: float = Field(gt=0.0)
    lines: list[LrcLineDTO] = Field(min_length=1)
    target: MusicTargetDTO
    detectiveChallenge: DetectiveChallengeDTO
    created_at: datetime


class MusicAttemptRecord(BaseModel):
    """Per-user challenge resolution and optional FSRS anchor record."""

    model_config = ConfigDict(extra="forbid")

    attempt_id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    excerpt_id: UUID
    selected_index: int = Field(ge=0, le=2)
    is_correct: bool
    replays_count: int = Field(default=0, ge=0)
    saved_fsrs_unit_id: UUID | None = None
    practice_completed: bool = False
    practice_sentence: str = ""
    completed_at: datetime


class MusicExcerptViewDTO(BaseModel):
    """REST view of one excerpt with learner progress flags."""

    model_config = ConfigDict(extra="forbid")

    excerpt_id: UUID
    track_id: UUID
    video_id: str
    cefr_band: str
    startSeconds: float
    endSeconds: float
    lines: list[LrcLineDTO]
    target_phrase: str
    target_type: MusicTargetType
    target_register: MusicRegisterType
    spokenToStandard: list[SpokenToStandardDTO] = Field(default_factory=list)
    challenge: PublicDetectiveChallengeDTO
    completed: bool = False
    last_is_correct: bool | None = None
    saved_fsrs_unit_id: UUID | None = None
    practice_completed: bool = False
    practice_sentence: str = ""


class MusicTrackWithExcerptsDTO(BaseModel):
    """Catalog track entry bundling track metadata and learner-ready excerpts."""

    model_config = ConfigDict(extra="forbid")

    track_id: UUID
    video_id: str
    title: str
    artist: str
    channel_title: str
    thumbnail_url: str
    duration_seconds: int
    embeddable: bool
    cefr_band: str
    source: MusicTrackSource
    excerpts: list[MusicExcerptViewDTO] = Field(default_factory=list)


class MusicCatalogResponse(BaseModel):
    """Payload returned by GET /api/v1/music/catalog."""

    model_config = ConfigDict(extra="forbid")

    tracks: list[MusicTrackWithExcerptsDTO] = Field(default_factory=list)
    youtube_api_configured: bool = False
    cefr_band: str
    tab_mode_active: bool = False
    tab_recommended_excerpt_cap: int | None = None
    tab_break_interval: int | None = None
    gamification: GamificationSnapshot


class MusicSearchRequest(BaseModel):
    """Request payload for searching embeddable YouTube music tracks."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=160)
    max_results: int = Field(default=5, ge=1, le=10)


class MusicSearchCandidateDTO(BaseModel):
    """Single YouTube search hit enriched with LRCLIB synced-lyrics availability."""

    model_config = ConfigDict(extra="forbid")

    video_id: str
    title: str
    channel_title: str
    thumbnail_url: str
    duration_seconds: int = Field(ge=0)
    embeddable: bool
    lrclib_synced_available: bool = False
    inferred_artist: str = ""
    inferred_track_title: str = ""


class MusicSearchResponse(BaseModel):
    """Payload returned by POST /api/v1/music/search."""

    model_config = ConfigDict(extra="forbid")

    youtube_api_configured: bool
    candidates: list[MusicSearchCandidateDTO] = Field(default_factory=list)


class MusicCurateRequest(BaseModel):
    """Request to ingest a YouTube track + LRC lyrics and generate Detective exercises."""

    model_config = ConfigDict(extra="forbid")

    video_id_or_url: str = Field(min_length=5, max_length=240)
    track_title: str | None = Field(default=None, max_length=160)
    artist_name: str | None = Field(default=None, max_length=160)
    raw_lrc_text: str | None = Field(default=None, max_length=40000)
    audio_offset_sec: float = Field(default=0.0, ge=-30.0, le=30.0)
    target_cefr_band: str | None = Field(default=None, max_length=8)


class MusicCurateResponse(BaseModel):
    """Created or updated curated track returned by POST /api/v1/music/curate."""

    model_config = ConfigDict(extra="forbid")

    track: MusicTrackWithExcerptsDTO
    lrc_source: Literal["manual", "lrclib", "existing_track"]
    newly_generated_count: int = Field(ge=0)


class MusicAttemptRequest(BaseModel):
    """Learner inference answer submitted after watching [startSeconds, endSeconds]."""

    model_config = ConfigDict(extra="forbid")

    selected_index: int = Field(ge=0, le=2)
    replays_count: int = Field(default=0, ge=0, le=50)
    save_to_fsrs: bool = True


class MusicAttemptResponse(BaseModel):
    """Resolution reveal (Context Clue + Focus on Form + FSRS sync) after attempt."""

    model_config = ConfigDict(extra="forbid")

    excerpt_id: UUID
    is_correct: bool
    selected_index: int = Field(ge=0, le=2)
    correct_index: int = Field(ge=0, le=2)
    context_clue: str
    form_note: str
    spoken_to_standard: list[SpokenToStandardDTO] = Field(default_factory=list)
    xp_awarded: int = Field(ge=0)
    fsrs_unit_id: UUID | None = None
    fsrs_skipped_reason: str | None = None
    # v2 (p12): False when the learner chose "multiple choice only" (preference respected).
    practice_invited: bool = True
    gamification: GamificationSnapshot


class MusicPracticeRequest(BaseModel):
    """Optional post-challenge Generation/Listen-and-Sing reinforcement step."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["written", "shadowing"] = "written"
    sentence: str = Field(default="", max_length=240)


class MusicPracticeResponse(BaseModel):
    """Feedback and gentle XP bonus for optional post-challenge practice."""

    model_config = ConfigDict(extra="forbid")

    excerpt_id: UUID
    accepted: bool
    feedback_pt: str
    xp_awarded: int = Field(ge=0)
    fsrs_unit_id: UUID | None = None
    gamification: GamificationSnapshot
