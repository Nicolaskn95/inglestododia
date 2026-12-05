"""Explicit FastAPI dependency providers decoupled from app instantiation."""

from __future__ import annotations

from fastapi import Depends, Request

from core.clock import ClockPort
from core.config import Settings, get_settings
from core.embeddings import EmbeddingPort
from core.gemini_client import GeminiInteractionsClient, GeminiPort, StubGeminiClient
from features.feedback_loop.state_machine import FeedbackStateMachine
from features.fsrs_scheduler.scheduler_port import FSRSSchedulerPort
from features.fsrs_scheduler.service import FSRSSchedulerService
from features.memory_rag.noticing_engine import NoticingEngine
from features.memory_rag.repository import MemoryRAGRepositoryPort
from features.music_immersion.lrclib_client import HttpLrclibClient, LrclibClientPort
from features.music_immersion.repository import MusicRepositoryPort
from features.music_immersion.service import MusicImmersionService
from features.music_immersion.youtube_client import YouTubeClientPort, YouTubeDataApiClient
from features.session_orch.service import SessionOrchestrationService
from features.telemetry.service import TelemetryService


def build_default_gemini_client(settings: Settings) -> GeminiPort:
    """Instantiate GeminiInteractionsClient (with configured model & thinking level) or Stub."""
    if settings.gemini_api_key.strip():
        return GeminiInteractionsClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            tts_model=settings.gemini_tts_model,
            thinking_level=settings.gemini_thinking_level,
        )
    return StubGeminiClient()


def build_default_youtube_client(settings: Settings) -> YouTubeClientPort:
    """Instantiate YouTubeDataApiClient using configured optional YOUTUBE_API_KEY."""
    return YouTubeDataApiClient(api_key=settings.youtube_api_key)


def build_default_lrclib_client(settings: Settings) -> LrclibClientPort:
    """Instantiate HttpLrclibClient with configured User-Agent header."""
    return HttpLrclibClient(user_agent=settings.lrclib_user_agent)


def get_rag_repo(request: Request) -> MemoryRAGRepositoryPort:
    """Resolve the active MemoryRAGRepositoryPort from FastAPI app state."""
    return request.app.state.rag_repo


def get_clock(request: Request) -> ClockPort:
    """Resolve the active ClockPort from FastAPI app state."""
    return request.app.state.clock


def get_embeddings(request: Request) -> EmbeddingPort:
    """Resolve the active EmbeddingPort from FastAPI app state."""
    return request.app.state.embeddings


def get_gemini_client(request: Request) -> GeminiPort:
    """Resolve the active GeminiPort from FastAPI app state."""
    return request.app.state.gemini_client


def get_fsrs_adapter(request: Request) -> FSRSSchedulerPort:
    """Resolve the active FSRSSchedulerPort from FastAPI app state."""
    return request.app.state.fsrs_adapter


def get_noticing_engine() -> NoticingEngine:
    """Return stateless NoticingEngine enforcing zero-L1 gloss and 120s window."""
    return NoticingEngine()


def get_fsrs_service(
    scheduler: FSRSSchedulerPort = Depends(get_fsrs_adapter),
    clock: ClockPort = Depends(get_clock),
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
) -> FSRSSchedulerService:
    """Compose FSRSSchedulerService with intraday idempotency backed by rag_repo."""
    return FSRSSchedulerService(
        scheduler=scheduler,
        clock=clock,
        review_log_store=rag_repo,
    )


def get_feedback_state_machine(
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
    gemini_client: GeminiPort = Depends(get_gemini_client),
    fsrs_service: FSRSSchedulerService = Depends(get_fsrs_service),
    clock: ClockPort = Depends(get_clock),
) -> FeedbackStateMachine:
    """Compose FeedbackStateMachine for 2-step corrective feedback endpoints."""
    return FeedbackStateMachine(
        repository=rag_repo,
        gemini_client=gemini_client,
        fsrs_service=fsrs_service,
        clock=clock,
        max_hint_rounds=get_settings().max_hint_rounds,
    )


def get_session_service(
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
    embeddings: EmbeddingPort = Depends(get_embeddings),
    gemini_client: GeminiPort = Depends(get_gemini_client),
    fsrs_adapter: FSRSSchedulerPort = Depends(get_fsrs_adapter),
    noticing_engine: NoticingEngine = Depends(get_noticing_engine),
    clock: ClockPort = Depends(get_clock),
    feedback_state_machine: FeedbackStateMachine = Depends(get_feedback_state_machine),
    fsrs_service: FSRSSchedulerService = Depends(get_fsrs_service),
) -> SessionOrchestrationService:
    """Compose SessionOrchestrationService for dashboard, warmup, production, and TTS."""
    return SessionOrchestrationService(
        repository=rag_repo,
        embedding_provider=embeddings,
        gemini_client=gemini_client,
        fsrs_scheduler=fsrs_adapter,
        noticing_engine=noticing_engine,
        clock=clock,
        feedback_state_machine=feedback_state_machine,
        fsrs_service=fsrs_service,
    )


def get_telemetry_service(
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
    clock: ClockPort = Depends(get_clock),
) -> TelemetryService:
    """Compose TelemetryService for cognitive progress and gap-map endpoints."""
    return TelemetryService(repository=rag_repo, clock=clock)


def get_music_repo(request: Request) -> MusicRepositoryPort:
    """Resolve the active MusicRepositoryPort from FastAPI app state."""
    return request.app.state.music_repo


def get_youtube_client(request: Request) -> YouTubeClientPort:
    """Resolve the active YouTubeClientPort from FastAPI app state."""
    return request.app.state.youtube_client


def get_lrclib_client(request: Request) -> LrclibClientPort:
    """Resolve the active LrclibClientPort from FastAPI app state."""
    return request.app.state.lrclib_client


def get_music_service(
    music_repo: MusicRepositoryPort = Depends(get_music_repo),
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
    embeddings: EmbeddingPort = Depends(get_embeddings),
    gemini_client: GeminiPort = Depends(get_gemini_client),
    youtube_client: YouTubeClientPort = Depends(get_youtube_client),
    lrclib_client: LrclibClientPort = Depends(get_lrclib_client),
    fsrs_service: FSRSSchedulerService = Depends(get_fsrs_service),
    clock: ClockPort = Depends(get_clock),
) -> MusicImmersionService:
    """Compose MusicImmersionService with YouTube, LRCLIB, Gemini, and FSRS."""
    return MusicImmersionService(
        music_repo=music_repo,
        rag_repo=rag_repo,
        embedding_provider=embeddings,
        gemini_client=gemini_client,
        youtube_client=youtube_client,
        lrclib_client=lrclib_client,
        fsrs_service=fsrs_service,
        clock=clock,
    )


__all__ = [
    "Settings",
    "build_default_gemini_client",
    "build_default_lrclib_client",
    "build_default_youtube_client",
    "get_clock",
    "get_embeddings",
    "get_feedback_state_machine",
    "get_fsrs_adapter",
    "get_fsrs_service",
    "get_gemini_client",
    "get_lrclib_client",
    "get_music_repo",
    "get_music_service",
    "get_noticing_engine",
    "get_rag_repo",
    "get_session_service",
    "get_settings",
    "get_telemetry_service",
    "get_youtube_client",
]
