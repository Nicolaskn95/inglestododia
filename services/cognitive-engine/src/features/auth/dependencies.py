"""FastAPI authentication and CEFR onboarding dependencies."""

from __future__ import annotations

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.clock import ClockPort
from core.config import Settings, get_settings
from core.dependencies import get_clock, get_rag_repo
from core.exceptions import AuthenticationError, OnboardingRequiredError
from features.auth.schemas import UserDocument
from features.auth.security import decode_access_token
from features.auth.service import AuthService
from features.memory_rag.repository import MemoryRAGRepositoryPort

_bearer_scheme = HTTPBearer(auto_error=False)


def get_auth_service(
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
    settings: Settings = Depends(get_settings),
    clock: ClockPort = Depends(get_clock),
) -> AuthService:
    """Compose AuthService with explicit DI dependencies."""
    return AuthService(repository=rag_repo, settings=settings, clock=clock)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
    clock: ClockPort = Depends(get_clock),
) -> UserDocument:
    """Validate Bearer JWT and return the authenticated UserDocument (HTTP 401 on failure)."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AuthenticationError("Authentication credentials were not provided.")

    user_id = decode_access_token(
        credentials.credentials,
        settings=settings,
        now_utc=clock.now_utc(),
    )
    return await auth_service.get_user_by_id(user_id)


async def require_onboarded_user(
    current_user: UserDocument = Depends(get_current_user),
) -> UserDocument:
    """Enforce completion of initial CEFR placement onboarding before practice routes."""
    if not current_user.onboarding_completed:
        raise OnboardingRequiredError(
            "Initial CEFR placement assessment is required before accessing learning sessions.",
            details={"user_id": str(current_user.user_id)},
        )
    return current_user


__all__ = [
    "get_auth_service",
    "get_current_user",
    "require_onboarded_user",
]
