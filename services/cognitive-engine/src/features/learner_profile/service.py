"""Learner profile use cases: motivations, goal, level proposal, preferences, speech nudge."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import UUID

from core.cefr import normalize_level
from core.clock import ClockPort
from core.config import Settings
from features.auth.schemas import CefrBand
from features.explicit_choice.policy import ExplicitChoiceKind, warning_for
from features.learner_profile.policy import (
    SPEECH_ACCEPT_MESSAGE_PT,
    SPEECH_REFUSAL_MESSAGE_PT,
    apply_speech_nudge_answer,
    compute_level_signal,
    evaluate_goal_check,
    is_motivation_prompt_due,
    preference_reminder,
    propose_level_change,
)
from features.learner_profile.schemas import (
    GoalCheckAnswerRequest,
    LearnerProfileDocument,
    LearnerProfileResponse,
    LevelChangeProposal,
    PersonalGoal,
    SetGoalRequest,
    SpeechNudgeAnswerResponse,
    UpdateLearnerPreferencesRequest,
)
from features.memory_rag.repository import MemoryRAGRepositoryPort
from features.session_orch.gamification import local_date_str


class LearnerProfileError(ValueError):
    """Raised when a profile action does not apply to the current state."""


def _parse_iso_date(raw: object) -> date | None:
    if isinstance(raw, str):
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    return None


def _parse_dt(raw: object) -> datetime | None:
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, str):
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


async def load_learner_profile(
    repository: MemoryRAGRepositoryPort,
    user_id: UUID,
) -> LearnerProfileDocument:
    """Load the learner profile, or an empty default one."""
    raw = await repository.get_learner_profile(user_id)
    if raw is None:
        return LearnerProfileDocument(user_id=user_id)
    return LearnerProfileDocument.model_validate(raw)


async def save_learner_profile(
    repository: MemoryRAGRepositoryPort,
    profile: LearnerProfileDocument,
    *,
    now_utc: datetime,
) -> LearnerProfileDocument:
    """Persist the learner profile with a fresh updated_at."""
    updated = profile.model_copy(update={"updated_at": now_utc})
    await repository.upsert_learner_profile(updated.user_id, updated.model_dump(mode="python"))
    return updated


class LearnerProfileService:
    """Application service for the learner profile slice."""

    def __init__(
        self,
        *,
        repository: MemoryRAGRepositoryPort,
        clock: ClockPort,
        settings: Settings,
    ) -> None:
        self._repository = repository
        self._clock = clock
        self._settings = settings

    async def _user_doc(self, user_id: UUID) -> dict[str, object]:
        raw = await self._repository.get_user_profile(user_id)
        if raw is None:
            raise LearnerProfileError(f"User '{user_id}' was not found.")
        return raw

    async def _excluded_unstable_dates(self, user_id: UUID, user_timezone: str) -> set[str]:
        """Local dates of TAB sessions with a non-stable state (left out of the level window)."""
        sessions = await self._repository.list_recent_sessions(user_id=user_id, limit=200)
        excluded: set[str] = set()
        for sess in sessions:
            if sess.get("cognitive_profile") != "tab_support":
                continue
            if sess.get("energy_mood_state") in {None, "stable"}:
                continue
            created = _parse_dt(sess.get("created_at"))
            if created is not None:
                excluded.add(local_date_str(created, user_timezone))
        return excluded

    async def _maybe_create_level_proposal(
        self,
        profile: LearnerProfileDocument,
        *,
        current_level: str,
        user_timezone: str,
        now_utc: datetime,
    ) -> LearnerProfileDocument:
        if profile.level_proposal is not None and profile.level_proposal.status == "pending":
            return profile
        cooldown = timedelta(days=self._settings.level_proposal_cooldown_days)
        if profile.last_level_proposal_at is not None and (
            now_utc - profile.last_level_proposal_at < cooldown
        ):
            return profile
        canonical = normalize_level(current_level)
        if canonical is None:
            return profile
        units = await self._repository.list_learning_units(profile.user_id)
        signal = compute_level_signal(
            units,
            current_level=canonical,
            now_utc=now_utc,
            window_days=self._settings.level_window_days,
            excluded_local_dates=await self._excluded_unstable_dates(
                profile.user_id, user_timezone
            ),
            user_timezone=user_timezone,
        )
        decision = propose_level_change(signal, current_level=canonical)
        if decision is None:
            return profile
        direction, target = decision
        target_level = normalize_level(target)
        if target_level is None:
            return profile
        proposal = LevelChangeProposal(
            from_level=canonical,
            to_level=target_level,
            direction=direction,
            signal=signal.score,
            evidence_count=signal.evidence_count,
            created_at=now_utc,
        )
        return profile.model_copy(
            update={"level_proposal": proposal, "last_level_proposal_at": now_utc}
        )

    async def get_profile_view(
        self,
        *,
        user_id: UUID,
        default_timezone: str,
        explicit_choice_warning: str | None = None,
    ) -> LearnerProfileResponse:
        """Profile projection with pending questions (motivations, goal check, level)."""
        now_utc = self._clock.now_utc()
        user = await self._user_doc(user_id)
        user_timezone = str(user.get("timezone") or default_timezone)
        raw_band = user.get("cefr_band")
        current_level = normalize_level(raw_band) if isinstance(raw_band, str) else None

        profile = await load_learner_profile(self._repository, user_id)
        original = profile
        if current_level is not None:
            profile = await self._maybe_create_level_proposal(
                profile,
                current_level=current_level,
                user_timezone=user_timezone,
                now_utc=now_utc,
            )

        raw_gamification = await self._repository.get_gamification(user_id)
        last_active = _parse_iso_date(
            raw_gamification.get("last_active_local_date") if raw_gamification else None
        )
        today_local = date.fromisoformat(local_date_str(now_utc, user_timezone))
        goal_check = evaluate_goal_check(
            goal=profile.personal_goal,
            today_local=today_local,
            last_active_local_date=last_active,
            inactivity_days=self._settings.goal_inactivity_days,
            achievement_flagged_at=profile.goal_achievement_flagged_at,
            snoozed_until=profile.goal_check_snoozed_until,
            now_utc=now_utc,
            user_timezone=user_timezone,
        )
        reminder = preference_reminder(
            profile.preferences,
            now_utc=now_utc,
            reminder_days=self._settings.preference_reminder_days,
        )
        if reminder is not None:
            profile = profile.model_copy(
                update={
                    "preferences": profile.preferences.model_copy(
                        update={"last_reminded_at": now_utc}
                    )
                }
            )
        if profile != original:
            profile = await save_learner_profile(self._repository, profile, now_utc=now_utc)

        pending_proposal = (
            profile.level_proposal
            if profile.level_proposal is not None and profile.level_proposal.status == "pending"
            else None
        )
        return LearnerProfileResponse(
            cefr_band=current_level,
            motivations=list(profile.motivations),
            motivation_prompt_due=is_motivation_prompt_due(
                motivations=profile.motivations,
                due_at=profile.motivation_prompt_due_at,
                now_utc=now_utc,
            ),
            personal_goal=profile.personal_goal,
            goal_history=list(profile.goal_history),
            goal_check=goal_check,
            level_change_proposal=pending_proposal,
            preferences=profile.preferences,
            preference_reminder_pt=reminder,
            explicit_choice_warning=explicit_choice_warning,
        )

    async def update_motivations(
        self, *, user_id: UUID, motivations: list[str], default_timezone: str
    ) -> LearnerProfileResponse:
        """Replace motivations (optional and revisitable)."""
        now_utc = self._clock.now_utc()
        profile = await load_learner_profile(self._repository, user_id)
        await save_learner_profile(
            self._repository,
            profile.model_copy(
                update={"motivations": motivations, "motivation_prompt_due_at": None}
            ),
            now_utc=now_utc,
        )
        return await self.get_profile_view(user_id=user_id, default_timezone=default_timezone)

    async def skip_motivations(
        self, *, user_id: UUID, default_timezone: str
    ) -> LearnerProfileResponse:
        """Skipping is fine: the question comes back later (motivation_prompt_due_at)."""
        now_utc = self._clock.now_utc()
        profile = await load_learner_profile(self._repository, user_id)
        due = now_utc + timedelta(days=self._settings.motivation_reprompt_days)
        await save_learner_profile(
            self._repository,
            profile.model_copy(update={"motivation_prompt_due_at": due}),
            now_utc=now_utc,
        )
        return await self.get_profile_view(user_id=user_id, default_timezone=default_timezone)

    async def set_goal(
        self, *, user_id: UUID, request: SetGoalRequest, default_timezone: str
    ) -> LearnerProfileResponse:
        """Set a new goal; the active one moves to the history as "changed"."""
        now_utc = self._clock.now_utc()
        profile = await load_learner_profile(self._repository, user_id)
        history = list(profile.goal_history)
        if profile.personal_goal is not None:
            previous = profile.personal_goal
            if previous.status == "active":
                previous = previous.model_copy(update={"status": "changed", "closed_at": now_utc})
            history.append(previous)
        new_goal = PersonalGoal(
            description=request.description,
            target_date=request.target_date,
            created_at=now_utc,
        )
        await save_learner_profile(
            self._repository,
            profile.model_copy(
                update={
                    "personal_goal": new_goal,
                    "goal_history": history,
                    "goal_achievement_flagged_at": None,
                    "goal_check_snoozed_until": None,
                }
            ),
            now_utc=now_utc,
        )
        return await self.get_profile_view(user_id=user_id, default_timezone=default_timezone)

    async def answer_goal_check(
        self, *, user_id: UUID, request: GoalCheckAnswerRequest, default_timezone: str
    ) -> LearnerProfileResponse:
        """Apply the learner's answer; only now may the goal status change."""
        now_utc = self._clock.now_utc()
        profile = await load_learner_profile(self._repository, user_id)
        goal = profile.personal_goal
        if goal is None or goal.status != "active":
            raise LearnerProfileError("There is no active goal to check.")
        if request.status == "active":
            # Still pursuing: take the new date, or drop a date that already passed.
            if request.new_target_date is not None:
                kept_date: date | None = request.new_target_date
            elif goal.target_date is not None and goal.target_date < now_utc.date():
                kept_date = None
            else:
                kept_date = goal.target_date
            updated_goal = goal.model_copy(update={"target_date": kept_date})
            snooze = now_utc + timedelta(days=self._settings.goal_inactivity_days)
            profile = profile.model_copy(
                update={
                    "personal_goal": updated_goal,
                    "goal_achievement_flagged_at": None,
                    "goal_check_snoozed_until": snooze,
                }
            )
        else:
            closed = goal.model_copy(update={"status": request.status, "closed_at": now_utc})
            profile = profile.model_copy(
                update={
                    "personal_goal": None,
                    "goal_history": [*profile.goal_history, closed],
                    "goal_achievement_flagged_at": None,
                    "goal_check_snoozed_until": None,
                }
            )
        await save_learner_profile(self._repository, profile, now_utc=now_utc)
        return await self.get_profile_view(user_id=user_id, default_timezone=default_timezone)

    async def flag_goal_achievement_mention(self, *, user_id: UUID) -> None:
        """The evaluator heard the learner say the goal was reached: ask, do not change."""
        now_utc = self._clock.now_utc()
        profile = await load_learner_profile(self._repository, user_id)
        if profile.personal_goal is None or profile.personal_goal.status != "active":
            return
        await save_learner_profile(
            self._repository,
            profile.model_copy(
                update={"goal_achievement_flagged_at": now_utc, "goal_check_snoozed_until": None}
            ),
            now_utc=now_utc,
        )

    async def _set_user_level(self, user_id: UUID, level: CefrBand, now_utc: datetime) -> None:
        user = await self._user_doc(user_id)
        updated = dict(user)
        updated["cefr_band"] = level
        updated["updated_at"] = now_utc
        await self._repository.upsert_user_profile(user_id, updated)

    async def answer_level_proposal(
        self, *, user_id: UUID, accept: bool, default_timezone: str
    ) -> LearnerProfileResponse:
        """The level changes only when the learner confirms the proposal."""
        now_utc = self._clock.now_utc()
        profile = await load_learner_profile(self._repository, user_id)
        proposal = profile.level_proposal
        if proposal is None or proposal.status != "pending":
            raise LearnerProfileError("There is no pending level proposal.")
        if accept:
            await self._set_user_level(user_id, proposal.to_level, now_utc)
        answered = proposal.model_copy(
            update={"status": "accepted" if accept else "declined", "responded_at": now_utc}
        )
        await save_learner_profile(
            self._repository,
            profile.model_copy(
                update={"level_proposal": answered, "last_level_proposal_at": now_utc}
            ),
            now_utc=now_utc,
        )
        return await self.get_profile_view(user_id=user_id, default_timezone=default_timezone)

    async def set_level(
        self, *, user_id: UUID, level: CefrBand, default_timezone: str
    ) -> LearnerProfileResponse:
        """Manual level adjustment, any time; a pending proposal is withdrawn."""
        now_utc = self._clock.now_utc()
        await self._set_user_level(user_id, level, now_utc)
        profile = await load_learner_profile(self._repository, user_id)
        if profile.level_proposal is not None and profile.level_proposal.status == "pending":
            profile = profile.model_copy(
                update={
                    "level_proposal": profile.level_proposal.model_copy(
                        update={"status": "declined", "responded_at": now_utc}
                    ),
                    "last_level_proposal_at": now_utc,
                }
            )
            await save_learner_profile(self._repository, profile, now_utc=now_utc)
        return await self.get_profile_view(user_id=user_id, default_timezone=default_timezone)

    async def update_preferences(
        self,
        *,
        user_id: UUID,
        request: UpdateLearnerPreferencesRequest,
        default_timezone: str,
    ) -> LearnerProfileResponse:
        """Turning a preference on is an explicit choice: recorded, respected, warned."""
        now_utc = self._clock.now_utc()
        profile = await load_learner_profile(self._repository, user_id)
        prefs = profile.preferences
        warnings: list[str] = []
        updates: dict[str, object] = {"last_reminded_at": now_utc}
        toggles = (
            (
                "multiple_choice_only",
                request.multiple_choice_only,
                ExplicitChoiceKind.MULTIPLE_CHOICE_ONLY,
            ),
            (
                "adaptations_disabled",
                request.adaptations_disabled,
                ExplicitChoiceKind.DISABLE_ADAPTATIONS,
            ),
        )
        for field, value, kind in toggles:
            if value is None:
                continue
            updates[field] = value
            if value and not getattr(prefs, field):
                await self._repository.record_explicit_choice(
                    user_id=user_id,
                    kind=kind.value,
                    created_at=now_utc,
                    context={"preference": field},
                )
                warnings.append(warning_for(kind))
        await save_learner_profile(
            self._repository,
            profile.model_copy(update={"preferences": prefs.model_copy(update=updates)}),
            now_utc=now_utc,
        )
        return await self.get_profile_view(
            user_id=user_id,
            default_timezone=default_timezone,
            explicit_choice_warning=" ".join(warnings) or None,
        )

    async def answer_speech_nudge(
        self, *, user_id: UUID, accepted: bool, is_tab: bool
    ) -> SpeechNudgeAnswerResponse:
        """Declining has no effect on XP, streak or pace; TAB refusals may pause invites."""
        now_utc = self._clock.now_utc()
        profile = await load_learner_profile(self._repository, user_id)
        state = apply_speech_nudge_answer(
            profile.speech_nudge,
            accepted=accepted,
            is_tab=is_tab,
            refusal_limit=self._settings.nudge_refusal_limit,
            cooldown_days=self._settings.nudge_cooldown_days,
            now_utc=now_utc,
        )
        await save_learner_profile(
            self._repository,
            profile.model_copy(update={"speech_nudge": state}),
            now_utc=now_utc,
        )
        return SpeechNudgeAnswerResponse(
            accepted=accepted,
            consecutive_refusals=state.consecutive_refusals,
            cooldown_until=state.cooldown_until,
            message_pt=SPEECH_ACCEPT_MESSAGE_PT if accepted else SPEECH_REFUSAL_MESSAGE_PT,
        )


__all__ = [
    "LearnerProfileError",
    "LearnerProfileService",
    "load_learner_profile",
    "save_learner_profile",
]
