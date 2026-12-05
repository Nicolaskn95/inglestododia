"""FastAPI routes for health, dashboard, 20/60/20 session lifecycle, production, and TTS."""

from __future__ import annotations

import math
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.datastructures import UploadFile as StarletteUploadFile

from core.config import Settings, get_settings
from core.dependencies import get_session_service
from features.auth.dependencies import require_onboarded_user
from features.auth.schemas import UserDocument
from features.session_orch.schemas import (
    CompleteSessionRequest,
    CreateSessionRequest,
    DailyDiagnosticSummaryResponse,
    HomeDashboardResponse,
    Modality,
    ProductionTurnResponse,
    ProductionTurnTextRequest,
    SessionBootstrapResponse,
    TtsSynthesizeRequest,
    WarmupEvaluationResponse,
    WarmupSubmitRequest,
)
from features.session_orch.service import SessionOrchestrationService

MAX_AUDIO_UPLOAD_BYTES: int = 20 * 1024 * 1024
MIN_AUDIO_DURATION_SEC: float = 0.5

router = APIRouter(prefix="/api/v1", tags=["session-orch"])


class HealthResponse(BaseModel):
    """Structured healthcheck payload."""

    model_config = ConfigDict(extra="forbid")

    status: str = "ok"
    service: str = "cognitive-engine"
    database: str
    vector_indexes_ready: bool


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service and database readiness probe",
)
async def health_endpoint(request: Request) -> HealthResponse:
    """Return service health, MongoDB connectivity state, and vector index readiness."""
    db_mode = str(getattr(request.app.state, "database_mode", "in_memory"))
    vector_ready = bool(getattr(request.app.state, "vector_indexes_ready", False))
    return HealthResponse(
        status="ok",
        service="cognitive-engine",
        database=db_mode,
        vector_indexes_ready=vector_ready,
    )


@router.get(
    "/dashboard/home",
    response_model=HomeDashboardResponse,
    summary="Fetch home dashboard telemetry, streak, due warmup count, and topic preview",
)
async def home_dashboard_endpoint(
    current_user: UserDocument = Depends(require_onboarded_user),
    service: SessionOrchestrationService = Depends(get_session_service),
    settings: Settings = Depends(get_settings),
) -> HomeDashboardResponse:
    """Return home screen cognitive progress and quick-setup defaults."""
    return await service.get_home_dashboard(
        user_id=current_user.user_id,
        default_cefr_band=current_user.cefr_band or settings.default_cefr_band,
        default_timezone=current_user.timezone,
        cognitive_profile=current_user.cognitive_profile,
    )


@router.post(
    "/sessions",
    response_model=SessionBootstrapResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Bootstrap a new 20/60/20 session with FSRS warmup and i+1 production scenario",
)
async def create_session_endpoint(
    payload: CreateSessionRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: SessionOrchestrationService = Depends(get_session_service),
    settings: Settings = Depends(get_settings),
) -> SessionBootstrapResponse:
    """Create and persist a new calibrated daily learning or interview session."""
    return await service.create_session(
        user_id=current_user.user_id,
        request=payload,
        default_cefr_band=current_user.cefr_band or settings.default_cefr_band,
        default_timezone=current_user.timezone,
        cognitive_profile=current_user.cognitive_profile,
    )


@router.get(
    "/sessions/{session_id}",
    response_model=SessionBootstrapResponse,
    summary="Retrieve a bootstrapped session by ID",
)
async def get_session_endpoint(
    session_id: UUID,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: SessionOrchestrationService = Depends(get_session_service),
) -> SessionBootstrapResponse:
    """Fetch a previously created session."""
    return await service.get_session(
        user_id=current_user.user_id,
        session_id=session_id,
    )


@router.post(
    "/sessions/{session_id}/warmup/{unit_id}/submit",
    response_model=WarmupEvaluationResponse,
    summary="Submit a Block 1 CR active-recall warmup response",
)
async def submit_warmup_item_endpoint(
    session_id: UUID,
    unit_id: UUID,
    payload: WarmupSubmitRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: SessionOrchestrationService = Depends(get_session_service),
) -> WarmupEvaluationResponse:
    """Evaluate a Block 1 warmup unit, recording FSRS CR review or dispatching Stage 1 prompt."""
    return await service.submit_warmup_item(
        user_id=current_user.user_id,
        session_id=session_id,
        unit_id=unit_id,
        request=payload,
        default_timezone=current_user.timezone,
    )


def _parse_form_float(raw: object, *, field_name: str, minimum: float) -> float:
    if isinstance(raw, StarletteUploadFile):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Field '{field_name}' must be a numeric value.",
        )
    try:
        parsed = float(str(raw))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Field '{field_name}' must be a valid number.",
        ) from exc
    if not math.isfinite(parsed) or parsed < minimum:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Field '{field_name}' must be >= {minimum}.",
        )
    return parsed


def _parse_form_int(raw: object, *, field_name: str, minimum: int) -> int:
    if isinstance(raw, StarletteUploadFile):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Field '{field_name}' must be an integer.",
        )
    try:
        parsed = int(str(raw))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Field '{field_name}' must be a valid integer.",
        ) from exc
    if parsed < minimum:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Field '{field_name}' must be >= {minimum}.",
        )
    return parsed


@router.post(
    "/sessions/{session_id}/production/turn",
    response_model=ProductionTurnResponse,
    summary="Submit a Block 2 speaking (multipart audio) or writing (JSON text) turn",
)
async def submit_production_turn_endpoint(
    session_id: UUID,
    request: Request,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: SessionOrchestrationService = Depends(get_session_service),
) -> ProductionTurnResponse:
    """Evaluate a Block 2 speaking or writing turn without leaking Stage 1 target corrections."""
    content_type = request.headers.get("content-type", "").lower()

    if "multipart/form-data" in content_type:
        form = await request.form()
        audio_field = form.get("audio")
        if not isinstance(audio_field, StarletteUploadFile):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Multipart payload must include an 'audio' file upload.",
            )
        audio_bytes = await audio_field.read()
        if not audio_bytes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Uploaded audio file cannot be empty.",
            )
        if len(audio_bytes) > MAX_AUDIO_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Uploaded audio file exceeds the 20 MB size limit.",
            )

        raw_duration = form.get("audio_duration_sec")
        audio_duration_sec = (
            _parse_form_float(
                raw_duration,
                field_name="audio_duration_sec",
                minimum=MIN_AUDIO_DURATION_SEC,
            )
            if raw_duration is not None
            else 1.0
        )
        raw_latency = form.get("response_latency_ms")
        response_latency_ms = (
            _parse_form_int(raw_latency, field_name="response_latency_ms", minimum=0)
            if raw_latency is not None
            else 0
        )
        audio_mime_type = audio_field.content_type or "audio/webm"
        return await service.submit_production_turn(
            user_id=current_user.user_id,
            session_id=session_id,
            modality=Modality.SPEAKING,
            audio_bytes=audio_bytes,
            audio_mime_type=audio_mime_type,
            audio_duration_sec=audio_duration_sec,
            response_latency_ms=response_latency_ms,
            edit_backtrack_count=0,
            default_timezone=current_user.timezone,
        )

    if "application/json" in content_type or not content_type:
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Request body must be valid JSON.",
            ) from exc
        try:
            payload = ProductionTurnTextRequest.model_validate(body)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=exc.errors(include_context=False),
            ) from exc
        return await service.submit_production_turn(
            user_id=current_user.user_id,
            session_id=session_id,
            modality=Modality.WRITING,
            text_input=payload.submission_text,
            response_latency_ms=payload.response_latency_ms,
            edit_backtrack_count=payload.edit_backtrack_count,
            default_timezone=current_user.timezone,
        )

    raise HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail="Unsupported Content-Type. Expected 'application/json' or 'multipart/form-data'.",
    )


@router.post(
    "/sessions/{session_id}/tts",
    responses={200: {"content": {"audio/wav": {}}}},
    summary="Synthesize interlocutor WAV audio for the active session",
)
async def synthesize_interlocutor_tts_endpoint(
    session_id: UUID,
    payload: TtsSynthesizeRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: SessionOrchestrationService = Depends(get_session_service),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Synthesize persona-calibrated WAV audio via Gemini TTS."""
    wav_bytes = await service.synthesize_interlocutor_tts(
        user_id=current_user.user_id,
        session_id=session_id,
        request=payload,
    )
    return Response(
        content=wav_bytes,
        media_type="audio/wav",
        headers={"X-TTS-Model": settings.gemini_tts_model},
    )


@router.post(
    "/sessions/{session_id}/rehearsal/finish",
    response_model=SessionBootstrapResponse,
    summary="End a Pressure Rehearsal simulation and start post-rehearsal hint cycles",
)
async def finish_rehearsal_endpoint(
    session_id: UUID,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: SessionOrchestrationService = Depends(get_session_service),
) -> SessionBootstrapResponse:
    """No correction during the rehearsal; hints for its errors start here (p22)."""
    return await service.finish_rehearsal(
        user_id=current_user.user_id,
        session_id=session_id,
    )


@router.post(
    "/sessions/{session_id}/complete",
    response_model=DailyDiagnosticSummaryResponse,
    summary="Finalize session, execute AtomicIngestionPipeline, and return diagnostic summary",
)
async def complete_session_endpoint(
    session_id: UUID,
    payload: CompleteSessionRequest | None = None,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: SessionOrchestrationService = Depends(get_session_service),
) -> DailyDiagnosticSummaryResponse:
    """Run anti-pollution ingestion, award completion XP/streak, and return diagnostic summary."""
    req = payload or CompleteSessionRequest()
    return await service.complete_session(
        user_id=current_user.user_id,
        session_id=session_id,
        request=req,
        default_timezone=current_user.timezone,
    )


@router.get(
    "/sessions/{session_id}/summary",
    response_model=DailyDiagnosticSummaryResponse,
    summary="Fetch persisted DailyDiagnosticSummaryResponse for a completed session",
)
async def get_session_summary_endpoint(
    session_id: UUID,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: SessionOrchestrationService = Depends(get_session_service),
) -> DailyDiagnosticSummaryResponse:
    """Return the daily diagnostic summary once /complete has been called."""
    return await service.get_session_summary(
        user_id=current_user.user_id,
        session_id=session_id,
    )
