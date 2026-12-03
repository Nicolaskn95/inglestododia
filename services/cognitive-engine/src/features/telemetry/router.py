"""FastAPI routes for Cognitive Telemetry dashboard (PRD RF-05)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from core.config import Settings, get_settings
from core.dependencies import get_telemetry_service
from features.telemetry.schemas import TelemetryOverviewResponse
from features.telemetry.service import TelemetryService

router = APIRouter(prefix="/api/v1/telemetry", tags=["telemetry"])


@router.get(
    "/overview",
    response_model=TelemetryOverviewResponse,
    summary="Fetch procedural memory migration rate, recurring gaps, and daily active volume",
)
async def telemetry_overview_endpoint(
    window_days: int = Query(default=30, ge=7, le=90),
    service: TelemetryService = Depends(get_telemetry_service),
    settings: Settings = Depends(get_settings),
) -> TelemetryOverviewResponse:
    """Return 30-day cognitive telemetry metrics over unified learning_units and sessions."""
    return await service.get_overview(
        user_id=settings.default_user_id,
        window_days=window_days,
        default_cefr_band=settings.default_cefr_band,
        default_timezone=settings.default_timezone,
    )
