"""Shared learner-level scale, from absolute beginner (pre_A1) to C2 (model p7, p25)."""

from __future__ import annotations

from typing import Literal

LearnerLevel = Literal["pre_A1", "A1", "A2", "B1", "B2", "C1", "C2"]

LEVEL_SEQUENCE: tuple[LearnerLevel, ...] = ("pre_A1", "A1", "A2", "B1", "B2", "C1", "C2")

LEVEL_RANK: dict[str, int] = {
    "PRE_A1": 0,
    "A1": 1,
    "A2": 2,
    "B1": 3,
    "B2": 4,
    "C1": 5,
    "C2": 6,
}

# Upper-cased bands that get plain Portuguese support and novice scaffolding.
BEGINNER_BANDS_UPPER: frozenset[str] = frozenset({"PRE_A1", "A1", "A2"})
# Upper-cased bands that use the most basic (A1-style) starters and clusters.
ENTRY_BANDS_UPPER: frozenset[str] = frozenset({"PRE_A1", "A1"})

# A placement score this low on the A1 band means an absolute beginner (pre_A1).
PRE_A1_MAX_PLACEMENT_SCORE: int = 9


def normalize_level(raw: str) -> LearnerLevel | None:
    """Return the canonical level spelling ("pre_A1", "A1", ...) or None if unknown."""
    upper = raw.strip().upper().replace("-", "_")
    if upper in {"PRE_A1", "PREA1", "A0"}:
        return "pre_A1"
    for level in LEVEL_SEQUENCE:
        if level.upper() == upper:
            return level
    return None


def level_rank(raw: str) -> int:
    """Rank of a level (pre_A1 = 0 ... C2 = 6); unknown values rank as B2."""
    return LEVEL_RANK.get(raw.strip().upper().replace("-", "_"), LEVEL_RANK["B2"])


def adjacent_level(raw: str, step: Literal[-1, 1]) -> LearnerLevel | None:
    """Level one step up or down, or None at the ends of the scale."""
    canonical = normalize_level(raw)
    if canonical is None:
        return None
    idx = LEVEL_SEQUENCE.index(canonical) + step
    if 0 <= idx < len(LEVEL_SEQUENCE):
        return LEVEL_SEQUENCE[idx]
    return None


__all__ = [
    "BEGINNER_BANDS_UPPER",
    "ENTRY_BANDS_UPPER",
    "LEVEL_RANK",
    "LEVEL_SEQUENCE",
    "LearnerLevel",
    "PRE_A1_MAX_PLACEMENT_SCORE",
    "adjacent_level",
    "level_rank",
    "normalize_level",
]
