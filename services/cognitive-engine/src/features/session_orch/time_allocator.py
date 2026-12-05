"""Deterministic 20% / 60% / 20% session time allocator.

v2 (model p11): the duration is the learner's *estimate*; the proportions only order the
blocks and never cut the session. The 5-minute option is available for every profile.
"""

from __future__ import annotations

from typing import Literal

from features.session_orch.schemas import TimeAllocation

STANDARD_ALLOWED_DURATIONS: frozenset[int] = frozenset({5, 10, 15, 20, 30})
TAB_ALLOWED_DURATIONS: frozenset[int] = frozenset({5, 10, 15, 20, 30})
ALLOWED_DURATIONS: frozenset[int] = STANDARD_ALLOWED_DURATIONS


def allocate_session_time(
    duration_minutes: Literal[5, 10, 15, 20, 30],
    *,
    allow_micro_duration: bool = False,
) -> TimeAllocation:
    """Slice a session into 20% warmup / 60% production / 20% feedback."""
    allowed = TAB_ALLOWED_DURATIONS if allow_micro_duration else STANDARD_ALLOWED_DURATIONS
    if duration_minutes not in allowed:
        raise ValueError(
            f"Unsupported session duration '{duration_minutes}'. Allowed values: {sorted(allowed)}."
        )

    total_seconds = duration_minutes * 60
    warmup_seconds = (total_seconds * 20) // 100
    production_seconds = (total_seconds * 60) // 100
    feedback_seconds = total_seconds - warmup_seconds - production_seconds
    warmup_item_cap = min(5, max(2, warmup_seconds // 60))

    return TimeAllocation(
        duration_minutes=duration_minutes,
        total_seconds=total_seconds,
        warmup_seconds=warmup_seconds,
        production_seconds=production_seconds,
        feedback_seconds=feedback_seconds,
        warmup_item_cap=warmup_item_cap,
    )
