"""FastAPI routes for initial CEFR placement assessment onboarding."""

from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Body, Depends

from core.clock import ClockPort
from core.dependencies import get_clock, get_embeddings, get_gemini_client, get_rag_repo
from core.embeddings import EmbeddingPort
from core.gemini_client import GeminiPort, TabPromptContext
from features.auth.dependencies import get_current_user
from features.auth.schemas import UserDocument, UserSessionDTO
from features.cefr_assessment.schemas import (
    CefrAssessmentRequest,
    CefrOnboardingResponse,
    SkipCefrOnboardingRequest,
)
from features.cefr_assessment.service import (
    CefrAssessmentRepositoryPort,
    CefrAssessmentService,
)
from features.memory_rag.repository import MemoryRAGRepositoryPort

router = APIRouter(prefix="/api/v1/onboarding", tags=["cefr-onboarding"])


def get_cefr_assessment_service(
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
    embeddings: EmbeddingPort = Depends(get_embeddings),
    gemini_client: GeminiPort = Depends(get_gemini_client),
    clock: ClockPort = Depends(get_clock),
) -> CefrAssessmentService:
    """Compose CefrAssessmentService with explicit DI ports."""
    return CefrAssessmentService(
        repository=cast(CefrAssessmentRepositoryPort, rag_repo),
        embedding_provider=embeddings,
        gemini_client=gemini_client,
        clock=clock,
    )


@router.post(
    "/cefr",
    response_model=CefrOnboardingResponse,
    summary="Evaluate initial English sample (text or audio transcript) into calibrated CEFR level",
)
async def assess_cefr_onboarding_endpoint(
    payload: CefrAssessmentRequest,
    current_user: UserDocument = Depends(get_current_user),
    service: CefrAssessmentService = Depends(get_cefr_assessment_service),
) -> CefrOnboardingResponse:
    """Assess user CEFR level, seed ErrorNodes into learning_units, and complete onboarding."""
    tab_context = (
        TabPromptContext(enabled=True) if current_user.cognitive_profile == "tab_support" else None
    )
    return await service.assess_and_persist(
        user_id=current_user.user_id,
        request=payload,
        tab_context=tab_context,
    )


@router.get(
    "/cefr/latest",
    response_model=CefrOnboardingResponse,
    summary="Retrieve the latest persisted CEFR onboarding assessment for the authenticated user",
)
async def get_latest_cefr_onboarding_endpoint(
    current_user: UserDocument = Depends(get_current_user),
    service: CefrAssessmentService = Depends(get_cefr_assessment_service),
) -> CefrOnboardingResponse:
    """Return latest CEFR placement assessment or raise 404 ResourceNotFoundError."""
    return await service.get_latest_assessment(user_id=current_user.user_id)


@router.post(
    "/cefr/skip",
    response_model=UserSessionDTO,
    summary="Skip initial CEFR assessment with chosen defaults and unlock the dashboard",
)
async def skip_cefr_onboarding_endpoint(
    payload: SkipCefrOnboardingRequest = Body(default_factory=SkipCefrOnboardingRequest),
    current_user: UserDocument = Depends(get_current_user),
    service: CefrAssessmentService = Depends(get_cefr_assessment_service),
) -> UserSessionDTO:
    """Complete onboarding without diagnostic testing using selected CEFR band and profile."""
    return await service.skip_onboarding(
        user_id=current_user.user_id,
        cefr_band=payload.cefr_band,
        cognitive_profile=payload.cognitive_profile,
    )
