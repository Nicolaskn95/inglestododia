"""FastAPI routes for authentication (/login, /me, /logout)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from features.auth.dependencies import get_auth_service, get_current_user
from features.auth.schemas import (
    AuthTokenResponse,
    LoginRequest,
    LogoutResponse,
    UpdatePreferencesRequest,
    UserDocument,
    UserSessionDTO,
)
from features.auth.service import AuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate user credentials and issue a Bearer JWT",
)
async def login_endpoint(
    payload: LoginRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthTokenResponse:
    """Verify normalized username and password, returning JWT and learner session metadata."""
    return await auth_service.authenticate_user(
        username=payload.username,
        password=payload.password,
    )


@router.get(
    "/me",
    response_model=UserSessionDTO,
    summary="Fetch authenticated learner session state",
)
async def get_me_endpoint(
    current_user: UserDocument = Depends(get_current_user),
) -> UserSessionDTO:
    """Return the authenticated learner profile projection without password_hash."""
    return current_user.to_session_dto()


@router.patch(
    "/preferences",
    response_model=UserSessionDTO,
    summary="Update authenticated learner cognitive preferences",
)
async def update_preferences_endpoint(
    payload: UpdatePreferencesRequest,
    current_user: UserDocument = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserSessionDTO:
    """Persist cognitive_profile preference and return the updated learner session DTO."""
    return await auth_service.update_preferences(
        user=current_user,
        cognitive_profile=payload.cognitive_profile,
    )


@router.post(
    "/logout",
    response_model=LogoutResponse,
    summary="Acknowledge stateless JWT logout",
)
async def logout_endpoint() -> LogoutResponse:
    """Stateless logout acknowledgment so clients can discard their Bearer token."""
    return LogoutResponse()


__all__ = ["router"]
