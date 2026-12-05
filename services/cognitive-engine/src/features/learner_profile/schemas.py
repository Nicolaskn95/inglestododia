"""Learner profile contracts: motivations, personal goal, level proposal, preferences, nudges.

Model propositions p3, p5, p9, p12, p13, p24, p25, p26 (pedagogy-engine §7.2-§7.4).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from features.auth.schemas import CefrBand

GoalStatus = Literal["active", "achieved", "changed"]
GoalCheckReason = Literal["target_date_passed", "inactivity", "achievement_mention"]
LevelDirection = Literal["up", "down"]
LevelProposalStatus = Literal["pending", "accepted", "declined"]
SpeechNudgeKind = Literal["invite", "reconnection"]

MAX_MOTIVATIONS: int = 5


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _ensure_utc_optional(value: datetime | None) -> datetime | None:
    return _ensure_utc(value) if value is not None else None


class PersonalGoal(BaseModel):
    """The learner's personal goal (p24); past goals move to goal_history."""

    model_config = ConfigDict(extra="forbid")

    goal_id: UUID = Field(default_factory=uuid4)
    description: str = Field(min_length=3, max_length=200)
    target_date: date | None = None
    status: GoalStatus = "active"
    created_at: datetime
    closed_at: datetime | None = None

    @field_validator("created_at")
    @classmethod
    def _norm_created(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @field_validator("closed_at")
    @classmethod
    def _norm_closed(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc_optional(value)


class LevelChangeProposal(BaseModel):
    """System-detected level change; the level only changes if the learner confirms (p25)."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: UUID = Field(default_factory=uuid4)
    from_level: CefrBand
    to_level: CefrBand
    direction: LevelDirection
    signal: float = Field(ge=-1.0, le=1.0)
    evidence_count: int = Field(ge=0)
    status: LevelProposalStatus = "pending"
    created_at: datetime
    responded_at: datetime | None = None

    @field_validator("created_at")
    @classmethod
    def _norm_created(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @field_validator("responded_at")
    @classmethod
    def _norm_responded(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc_optional(value)


class LearnerPreferences(BaseModel):
    """Permanent explicit-choice preferences (p12), recalled lightly."""

    model_config = ConfigDict(extra="forbid")

    multiple_choice_only: bool = False
    adaptations_disabled: bool = False
    last_reminded_at: datetime | None = None

    @field_validator("last_reminded_at")
    @classmethod
    def _norm_reminded(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc_optional(value)


class SpeechNudgeState(BaseModel):
    """Refusal tracking for the gradual speech nudge (p1, p5, p13)."""

    model_config = ConfigDict(extra="forbid")

    consecutive_refusals: int = Field(default=0, ge=0)
    cooldown_until: datetime | None = None
    last_offered_at: datetime | None = None
    last_offered_session_id: UUID | None = None

    @field_validator("cooldown_until", "last_offered_at")
    @classmethod
    def _norm_dt(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc_optional(value)


class LearnerProfileDocument(BaseModel):
    """Persisted learner profile in the learner_profiles collection (one per user)."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    motivations: list[str] = Field(default_factory=list, max_length=MAX_MOTIVATIONS)
    motivation_prompt_due_at: datetime | None = None
    personal_goal: PersonalGoal | None = None
    goal_history: list[PersonalGoal] = Field(default_factory=list)
    goal_achievement_flagged_at: datetime | None = None
    goal_check_snoozed_until: datetime | None = None
    level_proposal: LevelChangeProposal | None = None
    last_level_proposal_at: datetime | None = None
    preferences: LearnerPreferences = Field(default_factory=LearnerPreferences)
    speech_nudge: SpeechNudgeState = Field(default_factory=SpeechNudgeState)
    updated_at: datetime | None = None

    @field_validator(
        "motivation_prompt_due_at",
        "goal_achievement_flagged_at",
        "goal_check_snoozed_until",
        "last_level_proposal_at",
        "updated_at",
    )
    @classmethod
    def _norm_dt(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc_optional(value)


class GoalCheckPrompt(BaseModel):
    """A question to the learner about their goal; status never changes without an answer."""

    model_config = ConfigDict(extra="forbid")

    reason: GoalCheckReason
    message_pt: str


class SpeechNudgeDTO(BaseModel):
    """One short invitation to speak, or a reconnection message during the cooldown."""

    model_config = ConfigDict(extra="forbid")

    kind: SpeechNudgeKind
    message_pt: str
    task_pt: str | None = None


class LearnerProfileResponse(BaseModel):
    """Client projection of the learner profile and any pending questions."""

    model_config = ConfigDict(extra="forbid")

    cefr_band: CefrBand | None = None
    motivations: list[str] = Field(default_factory=list)
    motivation_prompt_due: bool = False
    personal_goal: PersonalGoal | None = None
    goal_history: list[PersonalGoal] = Field(default_factory=list)
    goal_check: GoalCheckPrompt | None = None
    level_change_proposal: LevelChangeProposal | None = None
    preferences: LearnerPreferences = Field(default_factory=LearnerPreferences)
    preference_reminder_pt: str | None = None
    explicit_choice_warning: str | None = None


def _clean_text(value: str) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) < 2:
        raise ValueError("Text must contain at least 2 visible characters.")
    return cleaned


class UpdateMotivationsRequest(BaseModel):
    """Replace the learner's motivations (optional, revisitable)."""

    model_config = ConfigDict(extra="forbid")

    motivations: list[str] = Field(max_length=MAX_MOTIVATIONS)

    @field_validator("motivations")
    @classmethod
    def _clean(cls, value: list[str]) -> list[str]:
        cleaned = [_clean_text(item)[:120] for item in value]
        return list(dict.fromkeys(cleaned))


class SetGoalRequest(BaseModel):
    """Set a new personal goal; an active one moves to the history as "changed"."""

    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=3, max_length=200)
    target_date: date | None = None

    @field_validator("description")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_text(value)


class GoalCheckAnswerRequest(BaseModel):
    """The learner's answer to a goal check: achieved, changed, or still active."""

    model_config = ConfigDict(extra="forbid")

    status: GoalStatus
    new_target_date: date | None = None


class LevelProposalAnswerRequest(BaseModel):
    """Accept or decline the pending level change proposal."""

    model_config = ConfigDict(extra="forbid")

    accept: bool


class SetLevelRequest(BaseModel):
    """Manual level adjustment, allowed at any time (p25)."""

    model_config = ConfigDict(extra="forbid")

    cefr_band: CefrBand


class UpdateLearnerPreferencesRequest(BaseModel):
    """Toggle permanent preferences; turning one on is an explicit choice with a warning."""

    model_config = ConfigDict(extra="forbid")

    multiple_choice_only: bool | None = None
    adaptations_disabled: bool | None = None


class SpeechNudgeAnswerRequest(BaseModel):
    """Learner accepted or declined the speech invitation (declining has no effect)."""

    model_config = ConfigDict(extra="forbid")

    accepted: bool


class SpeechNudgeAnswerResponse(BaseModel):
    """Outcome of a speech nudge answer."""

    model_config = ConfigDict(extra="forbid")

    accepted: bool
    consecutive_refusals: int = Field(ge=0)
    cooldown_until: datetime | None = None
    message_pt: str


__all__ = [
    "MAX_MOTIVATIONS",
    "GoalCheckAnswerRequest",
    "GoalCheckPrompt",
    "GoalCheckReason",
    "GoalStatus",
    "LearnerPreferences",
    "LearnerProfileDocument",
    "LearnerProfileResponse",
    "LevelChangeProposal",
    "LevelProposalAnswerRequest",
    "PersonalGoal",
    "SetGoalRequest",
    "SetLevelRequest",
    "SpeechNudgeAnswerRequest",
    "SpeechNudgeAnswerResponse",
    "SpeechNudgeDTO",
    "SpeechNudgeState",
    "UpdateLearnerPreferencesRequest",
    "UpdateMotivationsRequest",
]
