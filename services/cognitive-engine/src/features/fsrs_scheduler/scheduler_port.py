"""Injectable FSRS scheduler port and version-resilient py-fsrs adapter (v4/v5/v6)."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime
from typing import Protocol

from fsrs import Card, Rating, Scheduler, State

from features.fsrs_scheduler.schemas import FSRSCardState

DEFAULT_DESIRED_RETENTION: float = 0.90
DEFAULT_MAXIMUM_INTERVAL: int = 365
TARGET_REACHED_STABILITY_DAYS: float = 360.0
DEFAULT_FSRS_DECAY: float = -0.5
DEFAULT_FSRS_FACTOR: float = 19.0 / 81.0


class FSRSSchedulerPort(Protocol):
    """Protocol abstracting the spaced-repetition scheduler engine."""

    @property
    def fsrs_factor(self) -> float:
        """Power-law forgetting curve factor aligned with the MongoDB aggregation pipeline."""
        ...

    @property
    def fsrs_decay(self) -> float:
        """Power-law forgetting curve decay exponent aligned with the MongoDB pipeline."""
        ...

    def review_card(
        self,
        card_state: FSRSCardState,
        rating: Rating,
        now_utc: datetime,
    ) -> FSRSCardState:
        """Apply a canonical FSRS review and return the updated FSRSCardState."""
        ...

    def compute_retrievability(
        self,
        card_state: FSRSCardState,
        now_utc: datetime,
    ) -> float:
        """Compute current probability of recall R in [0.0, 1.0]."""
        ...


def _normalize_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _state_from_int(state_int: int) -> State:
    if state_int == 0:
        return getattr(State, "New", State.Learning)
    if state_int == 1:
        return State.Learning
    if state_int == 2:
        return State.Review
    return State.Relearning


class PyFSRSSchedulerAdapter:
    """Adapter wrapping py-fsrs Scheduler with compatibility across fsrs v4, v5, and v6."""

    def __init__(
        self,
        desired_retention: float = DEFAULT_DESIRED_RETENTION,
        maximum_interval: int = DEFAULT_MAXIMUM_INTERVAL,
    ) -> None:
        self._desired_retention: float = desired_retention
        self._maximum_interval: int = maximum_interval

        init_params = inspect.signature(Scheduler.__init__).parameters
        kwargs: dict[str, object] = {}
        if "desired_retention" in init_params:
            kwargs["desired_retention"] = desired_retention
        if "maximum_interval" in init_params:
            kwargs["maximum_interval"] = maximum_interval
        if "enable_fuzzing" in init_params:
            kwargs["enable_fuzzing"] = False

        self._scheduler: Scheduler = Scheduler(**kwargs)  # type: ignore[arg-type]
        self._decay, self._factor = self._extract_forgetting_curve_params()
        self._card_init_params: frozenset[str] = frozenset(
            inspect.signature(Card.__init__).parameters.keys()
        )
        self._review_params: frozenset[str] = frozenset(
            inspect.signature(self._scheduler.review_card).parameters.keys()
        )

    def _extract_forgetting_curve_params(self) -> tuple[float, float]:
        raw_params = getattr(self._scheduler, "parameters", None)
        if raw_params is not None and len(raw_params) >= 21:
            decay = -float(raw_params[20])
            if decay < 0.0:
                factor = (0.9 ** (1.0 / decay)) - 1.0
                return decay, factor
        return DEFAULT_FSRS_DECAY, DEFAULT_FSRS_FACTOR

    @property
    def desired_retention(self) -> float:
        """Return configured target retention."""
        return self._desired_retention

    @property
    def maximum_interval(self) -> int:
        """Return configured maximum interval in days."""
        return self._maximum_interval

    @property
    def fsrs_factor(self) -> float:
        """Return exact forgetting-curve factor for py-fsrs / MongoDB parity."""
        return self._factor

    @property
    def fsrs_decay(self) -> float:
        """Return exact forgetting-curve decay exponent for py-fsrs / MongoDB parity."""
        return self._decay

    def _to_fsrs_card(self, card_state: FSRSCardState) -> Card:
        if card_state.last_review_at is None and card_state.reps == 0:
            return Card()

        state_enum = _state_from_int(card_state.fsrs_state)
        step_val: int | None = None if state_enum == State.Review else (card_state.step or 0)
        candidate_kwargs: dict[str, object] = {
            "state": state_enum,
            "step": step_val,
            "stability": card_state.stability if card_state.stability > 0.0 else None,
            "difficulty": card_state.difficulty,
            "due": _normalize_utc(card_state.due_at),
            "last_review": (
                _normalize_utc(card_state.last_review_at)
                if card_state.last_review_at is not None
                else None
            ),
            "reps": card_state.reps,
            "lapses": card_state.lapses,
            "elapsed_days": int(card_state.elapsed_days),
            "scheduled_days": int(card_state.scheduled_days),
        }
        filtered = {
            key: val for key, val in candidate_kwargs.items() if key in self._card_init_params
        }
        return Card(**filtered)  # type: ignore[arg-type]

    def review_card(
        self,
        card_state: FSRSCardState,
        rating: Rating,
        now_utc: datetime,
    ) -> FSRSCardState:
        """Run py-fsrs review_card and preserve reps/lapses/target_reached invariants."""
        review_dt = _normalize_utc(now_utc)
        fsrs_card = self._to_fsrs_card(card_state)

        if "review_datetime" in self._review_params:
            updated_card, _review_log = self._scheduler.review_card(
                fsrs_card, rating, review_datetime=review_dt
            )
        else:
            updated_card, _review_log = self._scheduler.review_card(fsrs_card, rating, review_dt)

        prev_state = card_state.fsrs_state
        new_reps = card_state.reps + 1
        new_lapses = card_state.lapses + (1 if (rating == Rating.Again and prev_state == 2) else 0)

        if card_state.last_review_at is not None:
            elapsed_days = max(
                0.0,
                (review_dt - _normalize_utc(card_state.last_review_at)).total_seconds() / 86400.0,
            )
        else:
            elapsed_days = 0.0

        new_due = _normalize_utc(updated_card.due)
        scheduled_days = max(0.0, (new_due - review_dt).total_seconds() / 86400.0)
        new_stability = max(0.0, float(updated_card.stability or 0.0))
        raw_difficulty = float(updated_card.difficulty or card_state.difficulty)
        new_difficulty = max(1.0, min(10.0, raw_difficulty))
        new_state_int = int(
            updated_card.state.value if hasattr(updated_card.state, "value") else updated_card.state
        )
        raw_step = getattr(updated_card, "step", None)
        new_step = int(raw_step) if isinstance(raw_step, int) else None

        return FSRSCardState(
            due_at=new_due,
            stability=new_stability,
            difficulty=new_difficulty,
            elapsed_days=elapsed_days,
            scheduled_days=scheduled_days,
            reps=new_reps,
            lapses=new_lapses,
            fsrs_state=new_state_int,
            step=new_step,
            last_review_at=review_dt,
            target_reached=new_stability >= TARGET_REACHED_STABILITY_DAYS,
        )

    def compute_retrievability(
        self,
        card_state: FSRSCardState,
        now_utc: datetime,
    ) -> float:
        """Compute exact power-law retrievability matching py-fsrs and MongoDB $vectorSearch."""
        if card_state.last_review_at is None or card_state.stability <= 0.0:
            return 0.0
        current_dt = _normalize_utc(now_utc)
        last_dt = _normalize_utc(card_state.last_review_at)
        elapsed_days = max(0.0, (current_dt - last_dt).total_seconds() / 86400.0)
        retrievability = (
            1.0 + self._factor * (elapsed_days / max(card_state.stability, 0.01))
        ) ** self._decay
        return max(0.0, min(1.0, float(retrievability)))
