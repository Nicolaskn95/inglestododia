"""Application configuration loaded via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from uuid import UUID

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VALID_CEFR_BANDS: frozenset[str] = frozenset({"PRE_A1", "A1", "A2", "B1", "B2", "C1", "C2"})
VALID_THINKING_LEVELS: frozenset[str] = frozenset({"minimal", "low", "medium", "high"})


class Settings(BaseSettings):
    """Runtime settings for the cognitive-engine microservice."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mongodb_uri: str = "mongodb://localhost:27018/?directConnection=true"
    mongodb_db_name: str = "english_cognitive"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_thinking_level: str = "minimal"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_tts_model: str = "gemini-3.8-flash-lite-tts"
    youtube_api_key: str = ""
    lrclib_user_agent: str = "InglesTodoDia/1.0 (https://github.com/local/inglestododia)"
    default_user_id: UUID = UUID("00000000-0000-4000-8000-000000000001")
    default_cefr_band: str = "B2"
    default_timezone: str = "America/Sao_Paulo"
    jwt_secret_key: str = "dev-insecure-jwt-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_access_token_ttl_seconds: int = 60 * 60 * 24 * 7
    seed_users_on_startup: bool = True
    seed_nicolas_password: str = ""
    seed_flavia_password: str = ""
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    # Model-derived pedagogical defaults (configurable; see docs/prompts-spec.md §1).
    max_hint_rounds: int = Field(default=2, ge=1, le=3)
    streak_grace_days: int = Field(default=3, ge=0, le=14)
    # §7.2 speech nudge.
    speech_nudge_threshold: float = Field(default=0.2, ge=0.0, le=1.0)
    nudge_refusal_limit: int = Field(default=5, ge=1, le=20)
    nudge_cooldown_days: int = Field(default=14, ge=1, le=90)
    # §7.3 learner profile.
    motivation_reprompt_days: int = Field(default=7, ge=1, le=60)
    goal_inactivity_days: int = Field(default=21, ge=3, le=180)
    level_window_days: int = Field(default=28, ge=7, le=120)
    level_proposal_cooldown_days: int = Field(default=14, ge=1, le=90)
    # §7.4 permanent preferences are recalled lightly, not on every screen.
    preference_reminder_days: int = Field(default=7, ge=1, le=60)

    @field_validator("gemini_thinking_level")
    @classmethod
    def _validate_thinking_level(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in VALID_THINKING_LEVELS:
            raise ValueError(
                f"Invalid thinking_level '{value}'. "
                f"Expected one of {sorted(VALID_THINKING_LEVELS)}."
            )
        return normalized

    @field_validator("default_cefr_band")
    @classmethod
    def _validate_cefr_band(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in VALID_CEFR_BANDS:
            raise ValueError(
                f"Invalid CEFR band '{value}'. Expected one of {sorted(VALID_CEFR_BANDS)}."
            )
        return normalized


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()
