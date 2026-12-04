"""Deterministic performance-signal to py-fsrs Rating mapper (pedagogy-engine §2.2)."""

from __future__ import annotations

from fsrs import Rating

from features.fsrs_scheduler.schemas import PerformanceSignals, TaskMeasureType


def is_high_friction(signals: PerformanceSignals) -> bool:
    """Return True when production exhibited high cognitive friction."""
    if signals.modality == "speaking":
        if signals.ignore_latency_penalties:
            return False
        return signals.response_latency_ms > 3500 or signals.hesitation_ratio >= 0.30
    if signals.ignore_latency_penalties:
        return signals.edit_backtrack_count >= 3
    return signals.edit_backtrack_count >= 3 or signals.response_latency_ms > 8000


def is_automatic_fluency(signals: PerformanceSignals) -> bool:
    """Return True when production exhibited effortless automatic fluency."""
    if signals.modality == "speaking":
        return signals.response_latency_ms <= 1200 and signals.hesitation_ratio < 0.10
    return signals.edit_backtrack_count == 0 and signals.response_latency_ms <= 2500


def compute_fsrs_rating(signals: PerformanceSignals) -> Rating:
    """Map learner production signals to a deterministic FSRS Rating (priority 1..4).

    Precedence matrix (strictly top-down):
    1. Rating.Again (1): Recast shown OR failed without Stage 1 self-repair.
    2. Rating.Hard  (2): Stage 1 self-repair OR first-try with hint OR high friction.
    3. Rating.Easy  (4): First-try FR in novel context with automatic fluency (CR blocked).
    4. Rating.Good  (3): All remaining clean first-try successes.
    """
    # Priority 1 — Rating.Again (1)
    if signals.recast_shown or (
        not signals.produced_correctly_first_try and not signals.self_repaired_on_prompt
    ):
        return Rating.Again

    # Priority 2 — Rating.Hard (2)
    stage1_self_repair = (
        not signals.produced_correctly_first_try
        and signals.self_repaired_on_prompt
        and signals.attempt_count == 1
        and not signals.recast_shown
    )
    first_try_with_hint = signals.produced_correctly_first_try and signals.hint_used
    first_try_high_friction = signals.produced_correctly_first_try and is_high_friction(signals)
    if stage1_self_repair or first_try_with_hint or first_try_high_friction:
        return Rating.Hard

    # Priority 3 — Rating.Easy (4) (strictly blocked for CR warmup tasks)
    if (
        signals.produced_correctly_first_try
        and not signals.recast_shown
        and not signals.hint_used
        and signals.task_measure_type == TaskMeasureType.FR
        and signals.used_in_novel_context
        and is_automatic_fluency(signals)
    ):
        return Rating.Easy

    # Priority 4 — Rating.Good (3)
    if signals.produced_correctly_first_try and not signals.recast_shown and not signals.hint_used:
        return Rating.Good

    # Defensive fallback for inconsistent multi-attempt non-recast states
    return Rating.Again
