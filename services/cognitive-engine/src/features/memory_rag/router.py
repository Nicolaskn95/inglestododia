"""FastAPI routes for Schmidt Noticing confirmation within the 120-second window."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from core.clock import ClockPort
from core.dependencies import get_clock, get_noticing_engine, get_rag_repo
from features.auth.dependencies import require_onboarded_user
from features.auth.schemas import UserDocument
from features.memory_rag.noticing_engine import NoticingEngine
from features.memory_rag.repository import MemoryRAGRepositoryPort
from features.memory_rag.schemas import (
    NoticingActivateResponse,
    NoticingConfirmRequest,
    NoticingConfirmResponse,
)

router = APIRouter(prefix="/api/v1/noticing", tags=["memory-rag"])


@router.post(
    "/session/{session_id}/activate",
    response_model=NoticingActivateResponse,
    summary="Activate unstarted Block 2 scenario Noticing spans and sync remaining 120s clock",
)
async def activate_session_noticing_endpoint(
    session_id: UUID,
    current_user: UserDocument = Depends(require_onboarded_user),
    noticing_engine: NoticingEngine = Depends(get_noticing_engine),
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
    clock: ClockPort = Depends(get_clock),
) -> NoticingActivateResponse:
    """Start the 120s confirmation window once when Block 2 becomes visible."""
    return await noticing_engine.activate_session_spans(
        user_id=current_user.user_id,
        session_id=session_id,
        repository=rag_repo,
        clock=clock,
    )


@router.post(
    "/{span_id}/confirm",
    response_model=NoticingConfirmResponse,
    summary="Confirm active Noticing for a structural span within 120 seconds",
)
async def confirm_noticing_endpoint(
    span_id: UUID,
    payload: NoticingConfirmRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    noticing_engine: NoticingEngine = Depends(get_noticing_engine),
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
    clock: ClockPort = Depends(get_clock),
) -> NoticingConfirmResponse:
    """Transition a noticed structure to FSRS-eligible when confirmed within 120s."""
    return await noticing_engine.confirm_noticing(
        user_id=current_user.user_id,
        span_id=span_id,
        request=payload,
        repository=rag_repo,
        clock=clock,
    )
