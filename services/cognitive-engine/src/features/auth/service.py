"""Authentication service handling login verification and session projection."""

from __future__ import annotations

from datetime import UTC
from uuid import UUID

from pydantic import ValidationError

from core.clock import ClockPort
from core.config import Settings
from core.exceptions import AuthenticationError
from features.auth.schemas import (
    AuthTokenResponse,
    CognitiveProfile,
    UserDocument,
    UserSessionDTO,
    normalize_username,
)
from features.auth.security import create_access_token, verify_password
from features.memory_rag.repository import MemoryRAGRepositoryPort


class AuthService:
    """Domain service orchestrating user authentication and session retrieval."""

    def __init__(
        self,
        *,
        repository: MemoryRAGRepositoryPort,
        settings: Settings,
        clock: ClockPort,
    ) -> None:
        self._repository: MemoryRAGRepositoryPort = repository
        self._settings: Settings = settings
        self._clock: ClockPort = clock

    async def authenticate_user(self, username: str, password: str) -> AuthTokenResponse:
        """Authenticate normalized username + password and issue an HS256 Bearer JWT."""
        normalized = normalize_username(username)
        if not normalized:
            raise AuthenticationError("Invalid username or password.")

        raw_doc = await self._repository.get_user_by_username_normalized(normalized)
        if raw_doc is None:
            raise AuthenticationError("Invalid username or password.")

        try:
            user = UserDocument.model_validate(raw_doc)
        except ValidationError as exc:
            raise AuthenticationError("Invalid user account credentials.") from exc

        if not verify_password(password, user.password_hash):
            raise AuthenticationError("Invalid username or password.")

        token = create_access_token(
            user_id=user.user_id,
            username=user.username,
            settings=self._settings,
            now_utc=self._clock.now_utc(),
        )
        return AuthTokenResponse(
            access_token=token,
            token_type="bearer",
            expires_in_seconds=self._settings.jwt_access_token_ttl_seconds,
            user=user.to_session_dto(),
        )

    async def get_user_by_id(self, user_id: UUID) -> UserDocument:
        """Load and validate a UserDocument by user_id or raise AuthenticationError (401)."""
        raw_doc = await self._repository.get_user_profile(user_id)
        if raw_doc is None:
            raise AuthenticationError("Authenticated user account was not found.")
        try:
            return UserDocument.model_validate(raw_doc)
        except ValidationError as exc:
            raise AuthenticationError("Authenticated user account record is invalid.") from exc

    async def get_user_session(self, user_id: UUID) -> UserSessionDTO:
        """Retrieve safe public session DTO for user_id without exposing password_hash."""
        user = await self.get_user_by_id(user_id)
        return user.to_session_dto()

    async def update_preferences(
        self,
        *,
        user: UserDocument,
        cognitive_profile: CognitiveProfile,
    ) -> UserSessionDTO:
        """Persist cognitive_profile preference and return updated UserSessionDTO."""
        raw_now = self._clock.now_utc()
        now_utc = raw_now.replace(tzinfo=UTC) if raw_now.tzinfo is None else raw_now.astimezone(UTC)

        base_user = user
        existing_raw = await self._repository.get_user_profile(user.user_id)
        if existing_raw is not None:
            try:
                base_user = UserDocument.model_validate(existing_raw)
            except ValidationError:
                base_user = user

        updated_user = base_user.model_copy(
            update={
                "cognitive_profile": cognitive_profile,
                "updated_at": now_utc,
            }
        )
        await self._repository.upsert_user_profile(
            user.user_id,
            updated_user.model_dump(mode="python"),
        )
        return updated_user.to_session_dto()


__all__ = ["AuthService"]
