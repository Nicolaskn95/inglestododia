"""FastAPI routes for the hint-first corrective feedback loop."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from starlette.datastructures import UploadFile as StarletteUploadFile

from core.config import Settings, get_settings
from core.dependencies import get_feedback_state_machine, get_gemini_client
from core.gemini_client import GeminiPort, TabPromptContext
from features.auth.dependencies import require_onboarded_user
from features.auth.schemas import UserDocument
from features.feedback_loop.schemas import (
    ExplicitRevealRequest,
    FeedbackTurnResponse,
    Stage1PromptResponse,
    Stage2RecastResponse,
    SubmitAttemptRequest,
)
from features.feedback_loop.state_machine import FeedbackStateMachine

MAX_FEEDBACK_AUDIO_BYTES: int = 20 * 1024 * 1024

router = APIRouter(prefix="/api/v1/feedback", tags=["feedback-loop"])


@router.post(
    "/{error_node_id}/prompt",
    response_model=Stage1PromptResponse,
    summary="Dispatch Stage 1 leak-guarded prompt for a detected ErrorNode",
)
async def dispatch_stage1_prompt_endpoint(
    error_node_id: UUID,
    current_user: UserDocument = Depends(require_onboarded_user),
    state_machine: FeedbackStateMachine = Depends(get_feedback_state_machine),
) -> Stage1PromptResponse:
    """Transition detected -> prompted (hint round 1) without exposing target_correction."""
    tab_context = (
        TabPromptContext(enabled=True) if current_user.cognitive_profile == "tab_support" else None
    )
    return await state_machine.dispatch_stage1_prompt(
        user_id=current_user.user_id,
        error_node_id=error_node_id,
        tab_context=tab_context,
    )


@router.post(
    "/{error_node_id}/explicit-reveal",
    response_model=Stage2RecastResponse,
    summary="Show the corrected form at the learner's explicit request, with a warning",
)
async def explicit_reveal_endpoint(
    error_node_id: UUID,
    payload: ExplicitRevealRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    state_machine: FeedbackStateMachine = Depends(get_feedback_state_machine),
) -> Stage2RecastResponse:
    """Respect an explicit reveal request (p12); the learner must have seen the warning."""
    _ = payload
    return await state_machine.explicit_reveal(
        user_id=current_user.user_id,
        error_node_id=error_node_id,
    )


@router.post(
    "/{error_node_id}/attempt",
    response_model=FeedbackTurnResponse,
    summary="Submit Stage 1 self-repair or Stage 2 original reformulation (text or audio)",
)
async def submit_feedback_attempt_endpoint(
    error_node_id: UUID,
    request: Request,
    current_user: UserDocument = Depends(require_onboarded_user),
    state_machine: FeedbackStateMachine = Depends(get_feedback_state_machine),
    gemini_client: GeminiPort = Depends(get_gemini_client),
    settings: Settings = Depends(get_settings),
) -> FeedbackTurnResponse:
    """Evaluate a learner feedback attempt enforcing 2-step Lyster & Saito guardrails."""
    content_type = request.headers.get("content-type", "").lower()

    if "multipart/form-data" in content_type:
        form = await request.form()
        audio_field = form.get("audio")
        if not isinstance(audio_field, StarletteUploadFile):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Multipart feedback attempt must include an 'audio' file upload.",
            )
        audio_bytes = await audio_field.read()
        if not audio_bytes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Uploaded audio file cannot be empty.",
            )
        if len(audio_bytes) > MAX_FEEDBACK_AUDIO_BYTES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Uploaded audio file exceeds the 20 MB size limit.",
            )
        latency_raw = form.get("response_latency_ms")
        try:
            latency_ms = max(0, int(str(latency_raw))) if latency_raw is not None else 1500
        except ValueError:
            latency_ms = 1500

        analysis = await gemini_client.analyze_production(
            modality="speaking",
            session_mode="daily_learning",
            session_track="curated_topics",
            topic_title="Corrective Feedback Self-Repair",
            cefr_band=current_user.cefr_band or settings.default_cefr_band,
            watchlist_errors=[],
            audio_bytes=audio_bytes,
            audio_mime_type=audio_field.content_type or "audio/webm",
        )
        payload = SubmitAttemptRequest(
            submission=analysis.transcript,
            modality="speaking",
            response_latency_ms=latency_ms,
            hesitation_ratio=analysis.hesitation_ratio,
            edit_backtrack_count=0,
        )
    else:
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Request body must be valid JSON.",
            ) from exc
        try:
            payload = SubmitAttemptRequest.model_validate(body)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=exc.errors(include_context=False),
            ) from exc

    return await state_machine.submit_attempt(
        user_id=current_user.user_id,
        error_node_id=error_node_id,
        request=payload,
        user_timezone=current_user.timezone,
        ignore_latency_penalties=(
            True if current_user.cognitive_profile == "tab_support" else None
        ),
    )
