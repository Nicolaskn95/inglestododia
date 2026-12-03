"""Deterministic 20% / 60% / 20% session time allocator."""

from __future__ import annotations

from typing import Literal

from features.session_orch.schemas import TimeAllocation

ALLOWED_DURATIONS: frozenset[int] = frozenset({10, 15, 20, 30})


def allocate_session_time(duration_minutes: Literal[10, 15, 20, 30]) -> TimeAllocation:
    """Slice a 10, 15, 20, or 30-minute session into 20% warmup / 60% production / 20% feedback."""
    if duration_minutes not in ALLOWED_DURATIONS:
        raise ValueError(
            f"Unsupported session duration '{duration_minutes}'. "
            f"Allowed values: {sorted(ALLOWED_DURATIONS)}."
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
