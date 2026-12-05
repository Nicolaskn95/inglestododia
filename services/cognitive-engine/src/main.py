"""FastAPI application factory, CORS, lifespan MongoDB setup, and exception handlers."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from core.clock import ClockPort, SystemClock
from core.config import Settings, get_settings
from core.dependencies import (
    build_default_gemini_client,
    build_default_lrclib_client,
    build_default_youtube_client,
    get_clock,
    get_embeddings,
    get_fsrs_adapter,
    get_gemini_client,
    get_rag_repo,
)
from core.embeddings import (
    DeterministicHashEmbeddingProvider,
    EmbeddingPort,
    GeminiEmbeddingClient,
)
from core.exceptions import CognitiveEngineError
from core.gemini_client import GeminiPort
from core.indexes import ensure_indexes
from core.mongo import MongoDatabaseManager, seed_initial_users
from features.auth.router import router as auth_router
from features.cefr_assessment.router import router as cefr_router
from features.feedback_loop.router import router as feedback_router
from features.fsrs_scheduler.scheduler_port import FSRSSchedulerPort, PyFSRSSchedulerAdapter
from features.learner_profile.router import router as learner_profile_router
from features.memory_rag.repository import (
    InMemoryMemoryRAGRepository,
    MemoryRAGRepositoryPort,
    MongoVectorRAGRepository,
)
from features.memory_rag.router import router as noticing_router
from features.music_immersion.lrclib_client import LrclibClientPort
from features.music_immersion.repository import (
    InMemoryMusicRepository,
    MongoMusicRepository,
    MusicRepositoryPort,
)
from features.music_immersion.router import router as music_router
from features.music_immersion.seed_catalog import ensure_seed_music_catalog
from features.music_immersion.youtube_client import YouTubeClientPort
from features.session_orch.router import router as session_router
from features.telemetry.router import router as telemetry_router

logger = logging.getLogger(__name__)


def _build_default_embeddings(settings: Settings) -> EmbeddingPort:
    if settings.gemini_api_key.strip():
        return GeminiEmbeddingClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_embedding_model,
        )
    return DeterministicHashEmbeddingProvider()


def _build_default_gemini_client(settings: Settings) -> GeminiPort:
    return build_default_gemini_client(settings)


def create_app(
    *,
    settings: Settings | None = None,
    rag_repo: MemoryRAGRepositoryPort | None = None,
    music_repo: MusicRepositoryPort | None = None,
    clock: ClockPort | None = None,
    embeddings: EmbeddingPort | None = None,
    gemini_client: GeminiPort | None = None,
    youtube_client: YouTubeClientPort | None = None,
    lrclib_client: LrclibClientPort | None = None,
    fsrs_adapter: FSRSSchedulerPort | None = None,
    use_in_memory_repo: bool = False,
) -> FastAPI:
    """Create and configure the cognitive-engine FastAPI application."""
    resolved_settings = settings or get_settings()
    resolved_clock: ClockPort = clock or SystemClock()
    resolved_embeddings: EmbeddingPort = embeddings or _build_default_embeddings(resolved_settings)
    resolved_gemini: GeminiPort = gemini_client or _build_default_gemini_client(resolved_settings)
    resolved_youtube: YouTubeClientPort = youtube_client or build_default_youtube_client(
        resolved_settings
    )
    resolved_lrclib: LrclibClientPort = lrclib_client or build_default_lrclib_client(
        resolved_settings
    )
    resolved_fsrs: FSRSSchedulerPort = fsrs_adapter or PyFSRSSchedulerAdapter()
    explicit_repo = rag_repo is not None or use_in_memory_repo
    initial_repo: MemoryRAGRepositoryPort = rag_repo or InMemoryMemoryRAGRepository()
    initial_music_repo: MusicRepositoryPort = music_repo or InMemoryMusicRepository()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        mongo_manager: MongoDatabaseManager | None = None
        if not explicit_repo:
            mongo_manager = MongoDatabaseManager(resolved_settings)
            mongo_manager.connect()
            if await mongo_manager.ping():
                vector_ready = await ensure_indexes(mongo_manager.db)
                mongo_repo = MongoVectorRAGRepository(mongo_manager.db)
                if resolved_settings.seed_users_on_startup:
                    await seed_initial_users(
                        mongo_repo,
                        clock=resolved_clock,
                        settings=resolved_settings,
                    )
                application.state.rag_repo = mongo_repo
                if music_repo is None:
                    application.state.music_repo = MongoMusicRepository(mongo_manager.db)
                await ensure_seed_music_catalog(application.state.music_repo)
                application.state.database_mode = "connected"
                application.state.vector_indexes_ready = vector_ready
                logger.info(
                    "Connected to MongoDB '%s' (vector_indexes_ready=%s).",
                    resolved_settings.mongodb_db_name,
                    vector_ready,
                )
            else:
                logger.warning(
                    "MongoDB unreachable at '%s'; seeding in-memory repository fallback.",
                    resolved_settings.mongodb_uri,
                )
                if resolved_settings.seed_users_on_startup:
                    await seed_initial_users(
                        application.state.rag_repo,
                        clock=resolved_clock,
                        settings=resolved_settings,
                    )
                application.state.database_mode = "in_memory"
                application.state.vector_indexes_ready = False
                await ensure_seed_music_catalog(application.state.music_repo)
        elif use_in_memory_repo and rag_repo is None and resolved_settings.seed_users_on_startup:
            await seed_initial_users(
                application.state.rag_repo,
                clock=resolved_clock,
                settings=resolved_settings,
            )
            await ensure_seed_music_catalog(application.state.music_repo)

        try:
            yield
        finally:
            if mongo_manager is not None:
                await mongo_manager.close()

    application = FastAPI(
        title="English Cognitive System — Cognitive Engine",
        version="0.1.0",
        description=(
            "SLA-grounded pedagogy engine combining FSRS spaced repetition, "
            "atomic i+1 RAG ($vectorSearch), and 2-step corrective feedback."
        ),
        lifespan=lifespan,
    )

    application.state.settings = resolved_settings
    application.state.clock = resolved_clock
    application.state.embeddings = resolved_embeddings
    application.state.gemini_client = resolved_gemini
    application.state.youtube_client = resolved_youtube
    application.state.lrclib_client = resolved_lrclib
    application.state.fsrs_adapter = resolved_fsrs
    application.state.rag_repo = initial_repo
    application.state.music_repo = initial_music_repo
    application.state.database_mode = "in_memory"
    application.state.vector_indexes_ready = False

    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: resolved_settings

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(CognitiveEngineError)
    async def handle_cognitive_engine_error(
        _request: Request,
        exc: CognitiveEngineError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    application.include_router(auth_router)
    application.include_router(cefr_router)
    application.include_router(session_router)
    application.include_router(feedback_router)
    application.include_router(noticing_router)
    application.include_router(music_router)
    application.include_router(telemetry_router)
    application.include_router(learner_profile_router)

    return application


app = create_app()

__all__ = [
    "app",
    "create_app",
    "get_clock",
    "get_embeddings",
    "get_fsrs_adapter",
    "get_gemini_client",
    "get_rag_repo",
    "get_settings",
]
