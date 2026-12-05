"""Pydantic v2 contracts and username normalization for authentication and user state."""

from __future__ import annotations

import unicodedata
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

# v2 (p7, p25): the scale starts at the absolute beginner (pre_A1).
CefrBand = Literal["pre_A1", "A1", "A2", "B1", "B2", "C1", "C2"]
CognitiveProfile = Literal["standard", "tab_support"]


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def normalize_username(username: str) -> str:
    """Normalize username by stripping whitespace, removing accents (NFKD), and casefolding."""
    decomposed = unicodedata.normalize("NFKD", username.strip())
    stripped_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped_accents.casefold()


class CefrProfileSnapshot(BaseModel):
    """Summary snapshot of the learner's calibrated CEFR placement persisted on user profile."""

    model_config = ConfigDict(extra="forbid")

    cefr_level: CefrBand
    numeric_score: int = Field(ge=0, le=100)
    confidence_score: float = Field(ge=0.0, le=1.0)
    criteria_breakdown: dict[str, object]
    next_focus_pt: str
    gating_caps_triggered: list[str] = Field(default_factory=list)
    assessed_at: datetime

    @field_validator("assessed_at")
    @classmethod
    def _normalize_assessed_at(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class UserSessionDTO(BaseModel):
    """Public learner session projection exposed to clients (never contains password_hash)."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    username: str
    display_name: str
    onboarding_completed: bool
    cefr_band: CefrBand | None = None
    timezone: str
    cefr_profile: CefrProfileSnapshot | None = None
    cognitive_profile: CognitiveProfile = "standard"


class UserDocument(BaseModel):
    """Internal persisted user document stored in the MongoDB users collection."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    username: str
    username_normalized: str
    display_name: str
    password_hash: str
    onboarding_completed: bool = False
    cefr_band: CefrBand | None = None
    timezone: str = "America/Sao_Paulo"
    cefr_profile: CefrProfileSnapshot | None = None
    cognitive_profile: CognitiveProfile = "standard"
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def _normalize_timestamps(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    def to_session_dto(self) -> UserSessionDTO:
        """Project this internal user document into a safe client-facing session DTO."""
        return UserSessionDTO(
            user_id=self.user_id,
            username=self.username,
            display_name=self.display_name,
            onboarding_completed=self.onboarding_completed,
            cefr_band=self.cefr_band,
            timezone=self.timezone,
            cefr_profile=self.cefr_profile,
            cognitive_profile=self.cognitive_profile,
        )


class UpdatePreferencesRequest(BaseModel):
    """Learner cognitive profile preferences update payload."""

    model_config = ConfigDict(extra="forbid")

    cognitive_profile: CognitiveProfile


class LoginRequest(BaseModel):
    """Credential login request payload."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class AuthTokenResponse(BaseModel):
    """Bearer JWT login response envelope paired with safe user session metadata."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in_seconds: int
    user: UserSessionDTO


class LogoutResponse(BaseModel):
    """Stateless JWT logout confirmation envelope."""

    model_config = ConfigDict(extra="forbid")

    logged_out: Literal[True] = True


__all__ = [
    "AuthTokenResponse",
    "CefrBand",
    "CefrProfileSnapshot",
    "CognitiveProfile",
    "LoginRequest",
    "LogoutResponse",
    "UpdatePreferencesRequest",
    "UserDocument",
    "UserSessionDTO",
    "normalize_username",
]
