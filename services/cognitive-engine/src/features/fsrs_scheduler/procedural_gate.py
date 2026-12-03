"""Declarative-to-procedural memory migration gate and lapse demotion rules (§2.3)."""

from __future__ import annotations

from features.fsrs_scheduler.schemas import MemoryStage, MemoryUnitState

PROCEDURAL_STABILITY_DAYS: float = 21.0
PROCEDURAL_RECOVERY_STABILITY_DAYS: float = 30.0


def evaluate_memory_stage(unit: MemoryUnitState) -> MemoryStage:
    """Evaluate whether a learning unit qualifies for procedural memory.

    Standard path (zero lapses):
      fsrs_state == 2, stability >= 21.0, lapses == 0, reps >= 3,
      spontaneous_fr_successes >= 1.

    Post-lapse recovery path (lapses > 0):
      fsrs_state == 2, stability >= 30.0, lapses_last_30d == 0,
      consecutive_clean_reviews >= 4, spontaneous_fr_successes >= 2.
    """
    if unit.fsrs_state != 2:
        return MemoryStage.DECLARATIVE

    if (
        unit.lapses == 0
        and unit.stability >= PROCEDURAL_STABILITY_DAYS
        and unit.reps >= 3
        and unit.spontaneous_fr_successes >= 1
    ):
        return MemoryStage.PROCEDURAL

    if (
        unit.lapses > 0
        and unit.stability >= PROCEDURAL_RECOVERY_STABILITY_DAYS
        and unit.lapses_last_30d == 0
        and unit.consecutive_clean_reviews >= 4
        and unit.spontaneous_fr_successes >= 2
    ):
        return MemoryStage.PROCEDURAL

    return MemoryStage.DECLARATIVE


def apply_lapse_demotion(unit: MemoryUnitState) -> MemoryUnitState:
    """Immediately demote a unit to declarative memory upon a canonical Rating.Again lapse.

    Resets consecutive_clean_reviews to 0 and reopens feedback_state='detected'
    (with attempt_count=0) for ErrorNode units.
    """
    updates: dict[str, object] = {
        "memory_stage": MemoryStage.DECLARATIVE,
        "consecutive_clean_reviews": 0,
    }
    if unit.unit_type == "error_node":
        updates["feedback_state"] = "detected"
        updates["attempt_count"] = 0
    return unit.model_copy(update=updates)
