"""FastAPI routes for the Music Immersion (YouTube + .lrc + Detective) training mode."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status

from core.config import Settings, get_settings
from core.dependencies import get_music_service
from features.auth.dependencies import require_onboarded_user
from features.auth.schemas import UserDocument
from features.music_immersion.schemas import (
    MusicAttemptRequest,
    MusicAttemptResponse,
    MusicCatalogResponse,
    MusicCurateRequest,
    MusicCurateResponse,
    MusicPracticeRequest,
    MusicPracticeResponse,
    MusicSearchRequest,
    MusicSearchResponse,
)
from features.music_immersion.service import MusicImmersionService

router = APIRouter(prefix="/api/v1/music", tags=["music-immersion"])


@router.get(
    "/catalog",
    response_model=MusicCatalogResponse,
    summary="List curated songs and 6-15s Detective challenges calibrated to CEFR/TAB",
)
async def list_music_catalog_endpoint(
    current_user: UserDocument = Depends(require_onboarded_user),
    service: MusicImmersionService = Depends(get_music_service),
    settings: Settings = Depends(get_settings),
) -> MusicCatalogResponse:
    """Return music tracks ordered closest to learner CEFR level plus user progress."""
    return await service.get_catalog(
        user_id=current_user.user_id,
        default_cefr_band=current_user.cefr_band or settings.default_cefr_band,
        default_timezone=current_user.timezone or settings.default_timezone,
    )


@router.post(
    "/search",
    response_model=MusicSearchResponse,
    summary="Search embeddable YouTube music videos and probe LRCLIB availability",
)
async def search_music_videos_endpoint(
    payload: MusicSearchRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: MusicImmersionService = Depends(get_music_service),
) -> MusicSearchResponse:
    """Query YouTube Data API v3 (embeddable music) paired with LRCLIB sync availability."""
    _ = current_user
    return await service.search_youtube(query=payload.query, max_results=payload.max_results)


@router.post(
    "/curate",
    response_model=MusicCurateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest YouTube videoId + .lrc lyrics and generate Context-Inference exercises",
)
async def curate_music_track_endpoint(
    payload: MusicCurateRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: MusicImmersionService = Depends(get_music_service),
    settings: Settings = Depends(get_settings),
) -> MusicCurateResponse:
    """Validate YouTube embeddability, parse LRC, run Gemini curator, and persist in MongoDB."""
    return await service.curate_track(
        user_id=current_user.user_id,
        request=payload,
        default_cefr_band=current_user.cefr_band or settings.default_cefr_band,
        default_timezone=current_user.timezone or settings.default_timezone,
    )


@router.post(
    "/excerpts/{excerpt_id}/attempt",
    response_model=MusicAttemptResponse,
    summary="Submit Context-Inference answer, reveal Focus on Form, and optionally save FSRS chunk",
)
async def submit_music_attempt_endpoint(
    excerpt_id: UUID,
    payload: MusicAttemptRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: MusicImmersionService = Depends(get_music_service),
    settings: Settings = Depends(get_settings),
) -> MusicAttemptResponse:
    """Evaluate answer, reveal contextClue + formNote + spokenToStandard, and store ActiveChunk."""
    return await service.submit_attempt(
        user_id=current_user.user_id,
        excerpt_id=excerpt_id,
        request=payload,
        default_cefr_band=current_user.cefr_band or settings.default_cefr_band,
        default_timezone=current_user.timezone or settings.default_timezone,
    )


@router.post(
    "/excerpts/{excerpt_id}/practice",
    response_model=MusicPracticeResponse,
    summary="Submit optional post-challenge sentence production or Listen-and-Sing shadowing",
)
async def submit_music_practice_endpoint(
    excerpt_id: UUID,
    payload: MusicPracticeRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: MusicImmersionService = Depends(get_music_service),
    settings: Settings = Depends(get_settings),
) -> MusicPracticeResponse:
    """Evaluate optional production or shadowing reinforcement without FSRS penalties."""
    return await service.submit_practice(
        user_id=current_user.user_id,
        excerpt_id=excerpt_id,
        request=payload,
        default_cefr_band=current_user.cefr_band or settings.default_cefr_band,
        default_timezone=current_user.timezone or settings.default_timezone,
    )
