"""Pure, deterministic rules for the learner profile (pedagogy-engine §7.2-§7.4).

No I/O here: every function takes plain data and returns a decision, so each rule has
deterministic unit tests.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from core.cefr import adjacent_level, level_rank
from features.feedback_loop.schemas import FeedbackState
from features.learner_profile.schemas import (
    GoalCheckPrompt,
    LearnerPreferences,
    PersonalGoal,
    SpeechNudgeDTO,
    SpeechNudgeState,
)
from features.memory_rag.schemas import LearningUnitDocument, UnitType
from features.session_orch.gamification import local_date_str

SPEECH_SHARE_WINDOW_DAYS: int = 14
LEVEL_MIN_EVIDENCE: int = 8
LEVEL_UP_THRESHOLD: float = 0.5
LEVEL_DOWN_THRESHOLD: float = -0.45
ABOVE_LEVEL_CHUNKS_FOR_FULL_SIGNAL: int = 5

SPEECH_INVITE_MESSAGE_PT: str = (
    "Que tal dizer em voz alta a frase que você acabou de escrever? "
    "Falar um pouquinho de cada vez é o que destrava a conversação."
)
SPEECH_INVITE_TASK_PT: str = "Depois de escrever, diga sua frase em voz alta uma vez."
SPEECH_REFUSAL_MESSAGE_PT: str = "Tudo bem, sem problema. Recusar não muda nada no seu progresso."
SPEECH_ACCEPT_MESSAGE_PT: str = "Boa! Cada frase falada deixa a conversa mais perto."


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _parse_dt(raw: object) -> datetime | None:
    if isinstance(raw, datetime):
        return _ensure_utc(raw)
    if isinstance(raw, str):
        try:
            return _ensure_utc(datetime.fromisoformat(raw.replace("Z", "+00:00")))
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------------------
# §7.2 Gradual speech nudge
# ---------------------------------------------------------------------------


def compute_speech_share(
    sessions: Iterable[Mapping[str, object]],
    *,
    now_utc: datetime,
    window_days: int = SPEECH_SHARE_WINDOW_DAYS,
) -> float:
    """Share of production turns spoken (vs. written) in the trailing window."""
    cutoff = _ensure_utc(now_utc) - timedelta(days=window_days)
    spoken = 0
    total = 0
    for sess in sessions:
        created = _parse_dt(sess.get("created_at"))
        if created is None or created < cutoff:
            continue
        raw_turns = sess.get("turn_count", 0)
        turns = raw_turns if isinstance(raw_turns, int) and raw_turns > 0 else 0
        total += turns
        if sess.get("modality") == "speaking":
            spoken += turns
    if total == 0:
        return 0.0
    return round(spoken / total, 4)


def build_reconnection_message(motivations: Sequence[str]) -> str:
    """Reconnection message anchored on the learner's declared motivations (no speech ask)."""
    if motivations:
        return (
            f"Lembrete do seu porquê: {motivations[0]}. "
            "Cada frase de hoje deixa isso um pouco mais perto."
        )
    return "Você está construindo sua conversação aos poucos. Cada sessão conta, no seu ritmo."


def decide_speech_nudge(
    *,
    speech_share: float,
    threshold: float,
    modality: str,
    is_tab: bool,
    energy_mood_state: str,
    nudge_state: SpeechNudgeState,
    motivations: Sequence[str],
    now_utc: datetime,
) -> SpeechNudgeDTO | None:
    """Offer at most one short speaking invitation, or a reconnection message in cooldown."""
    if is_tab and energy_mood_state in {"low_energy", "accelerated"}:
        return None
    if nudge_state.cooldown_until is not None and _ensure_utc(now_utc) < (
        nudge_state.cooldown_until
    ):
        return SpeechNudgeDTO(
            kind="reconnection",
            message_pt=build_reconnection_message(motivations),
        )
    if modality != "writing" or speech_share >= threshold:
        return None
    return SpeechNudgeDTO(
        kind="invite",
        message_pt=SPEECH_INVITE_MESSAGE_PT,
        task_pt=SPEECH_INVITE_TASK_PT,
    )


def apply_speech_nudge_answer(
    state: SpeechNudgeState,
    *,
    accepted: bool,
    is_tab: bool,
    refusal_limit: int,
    cooldown_days: int,
    now_utc: datetime,
) -> SpeechNudgeState:
    """Track refusals; for TAB, repeated refusals pause invitations for the cooldown."""
    if accepted:
        return state.model_copy(update={"consecutive_refusals": 0})
    refusals = state.consecutive_refusals + 1
    if is_tab and refusals >= refusal_limit:
        return state.model_copy(
            update={
                "consecutive_refusals": 0,
                "cooldown_until": _ensure_utc(now_utc) + timedelta(days=cooldown_days),
            }
        )
    return state.model_copy(update={"consecutive_refusals": refusals})


# ---------------------------------------------------------------------------
# §7.3 Motivations and personal goal
# ---------------------------------------------------------------------------


def is_motivation_prompt_due(
    *,
    motivations: Sequence[str],
    due_at: datetime | None,
    now_utc: datetime,
) -> bool:
    """Ask for motivations while none are declared, unless the learner skipped recently."""
    if motivations:
        return False
    return due_at is None or _ensure_utc(now_utc) >= due_at


def evaluate_goal_check(
    *,
    goal: PersonalGoal | None,
    today_local: date,
    last_active_local_date: date | None,
    inactivity_days: int,
    achievement_flagged_at: datetime | None,
    snoozed_until: datetime | None,
    now_utc: datetime,
    user_timezone: str,
) -> GoalCheckPrompt | None:
    """Return a question about the active goal; the status never changes without an answer."""
    if goal is None or goal.status != "active":
        return None
    if snoozed_until is not None and _ensure_utc(now_utc) < snoozed_until:
        return None
    label = f"“{goal.description}”"
    if achievement_flagged_at is not None:
        return GoalCheckPrompt(
            reason="achievement_mention",
            message_pt=(
                f"Parece que você contou que conseguiu {label}. "
                "Quer marcar esse objetivo como alcançado?"
            ),
        )
    if goal.target_date is not None and today_local > goal.target_date:
        return GoalCheckPrompt(
            reason="target_date_passed",
            message_pt=(
                f"A data que você escolheu para {label} passou. "
                "Como está esse objetivo: alcançado, mudou ou ainda vale?"
            ),
        )
    goal_start = date.fromisoformat(local_date_str(goal.created_at, user_timezone))
    reference = max(d for d in (goal_start, last_active_local_date) if d is not None)
    if (today_local - reference).days >= inactivity_days:
        return GoalCheckPrompt(
            reason="inactivity",
            message_pt=(
                f"Faz um tempo que não praticamos rumo a {label}. "
                "Esse objetivo ainda faz sentido para você?"
            ),
        )
    return None


# ---------------------------------------------------------------------------
# §7.3 Level signal and proposal
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LevelSignal:
    """Aggregated level evidence in the window (-1 = struggling, +1 = above level)."""

    score: float
    evidence_count: int
    above_level_chunks: int
    error_trend: float
    resolved_fraction: float


def compute_level_signal(
    units: Sequence[LearningUnitDocument],
    *,
    current_level: str,
    now_utc: datetime,
    window_days: int,
    excluded_local_dates: set[str],
    user_timezone: str,
) -> LevelSignal:
    """Combine above-level chunks, error trend and resolved level errors (p25).

    Units created on excluded days (TAB days with an unstable state) are left out.
    """
    now = _ensure_utc(now_utc)
    window_start = now - timedelta(days=window_days)
    midpoint = now - timedelta(days=window_days / 2)
    current_rank = level_rank(current_level)

    def in_window(unit: LearningUnitDocument) -> bool:
        created = _ensure_utc(unit.created_at)
        if created < window_start:
            return False
        return local_date_str(created, user_timezone) not in excluded_local_dates

    windowed = [unit for unit in units if in_window(unit)]
    chunks = [u for u in windowed if u.unit_type == UnitType.ACTIVE_CHUNK]
    errors = [u for u in windowed if u.unit_type == UnitType.ERROR_NODE]
    above_level_chunks = sum(1 for u in chunks if level_rank(u.cefr_band) > current_rank)

    older = sum(1 for u in errors if _ensure_utc(u.created_at) < midpoint)
    recent = len(errors) - older
    if older + recent > 0:
        error_trend = (older - recent) / (older + recent)
    else:
        # Producing new expressions with no new errors at all is a positive trend.
        error_trend = 1.0 if chunks else 0.0

    level_errors = [
        u
        for u in units
        if u.unit_type == UnitType.ERROR_NODE and level_rank(u.cefr_band) == current_rank
    ]
    resolved = sum(1 for u in level_errors if u.feedback_state == FeedbackState.RESOLVED)
    resolved_fraction = resolved / len(level_errors) if level_errors else 0.5

    chunk_score = min(1.0, above_level_chunks / ABOVE_LEVEL_CHUNKS_FOR_FULL_SIGNAL)
    score = 0.4 * chunk_score + 0.3 * error_trend + 0.3 * (2 * resolved_fraction - 1)
    return LevelSignal(
        score=round(max(-1.0, min(1.0, score)), 4),
        evidence_count=len(windowed),
        above_level_chunks=above_level_chunks,
        error_trend=round(error_trend, 4),
        resolved_fraction=round(resolved_fraction, 4),
    )


def propose_level_change(
    signal: LevelSignal,
    *,
    current_level: str,
) -> tuple[Literal["up", "down"], str] | None:
    """Return (direction, target level) when the signal crosses a threshold."""
    if signal.evidence_count < LEVEL_MIN_EVIDENCE:
        return None
    if signal.score >= LEVEL_UP_THRESHOLD:
        target = adjacent_level(current_level, 1)
        return ("up", target) if target is not None else None
    if signal.score <= LEVEL_DOWN_THRESHOLD:
        target = adjacent_level(current_level, -1)
        return ("down", target) if target is not None else None
    return None


# ---------------------------------------------------------------------------
# Constancy: lighter return after a long absence (p6)
# ---------------------------------------------------------------------------

WELCOME_BACK_MESSAGE_PT: str = (
    "Que bom ter você de volta! Hoje começamos leve: só revisão do que você já conhece, "
    "sem conteúdo novo. Tudo o que você já praticou continua contando."
)


def is_returning_after_absence(
    *,
    last_active_local_date: date | None,
    today_local: date,
    streak_grace_days: int,
) -> bool:
    """True when the gap since the last practiced day is larger than the absence margin."""
    if last_active_local_date is None:
        return False
    gap_days = (today_local - last_active_local_date).days
    return gap_days > max(1, streak_grace_days)


# ---------------------------------------------------------------------------
# §7.4 Permanent preferences, recalled lightly
# ---------------------------------------------------------------------------


def preference_reminder(
    preferences: LearnerPreferences,
    *,
    now_utc: datetime,
    reminder_days: int,
) -> str | None:
    """Return a light reminder at most once every reminder_days, or None."""
    if not (preferences.multiple_choice_only or preferences.adaptations_disabled):
        return None
    last = preferences.last_reminded_at
    if last is not None and _ensure_utc(now_utc) - last < timedelta(days=reminder_days):
        return None
    parts: list[str] = []
    if preferences.multiple_choice_only:
        parts.append(
            "você preferiu exercícios de escolha; quando quiser, tente criar uma frase sua, "
            "que é o que destrava a fala"
        )
    if preferences.adaptations_disabled:
        parts.append("as adaptações estão desligadas e podem ser ligadas a qualquer momento")
    return "Lembrete leve: " + "; ".join(parts) + "."


__all__ = [
    "LEVEL_DOWN_THRESHOLD",
    "LEVEL_MIN_EVIDENCE",
    "LEVEL_UP_THRESHOLD",
    "SPEECH_ACCEPT_MESSAGE_PT",
    "SPEECH_REFUSAL_MESSAGE_PT",
    "WELCOME_BACK_MESSAGE_PT",
    "LevelSignal",
    "apply_speech_nudge_answer",
    "build_reconnection_message",
    "compute_level_signal",
    "compute_speech_share",
    "decide_speech_nudge",
    "evaluate_goal_check",
    "is_motivation_prompt_due",
    "is_returning_after_absence",
    "preference_reminder",
    "propose_level_change",
]
