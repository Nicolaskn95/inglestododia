"""Deterministic tests for the 20% / 60% / 20% session time allocator."""

from __future__ import annotations

from typing import Literal

import pytest

from features.session_orch.time_allocator import allocate_session_time


@pytest.mark.parametrize(
    (
        "duration_minutes",
        "expected_warmup",
        "expected_production",
        "expected_feedback",
        "expected_cap",
    ),
    [
        (10, 120, 360, 120, 2),
        (15, 180, 540, 180, 3),
        (20, 240, 720, 240, 4),
        (30, 360, 1080, 360, 5),
    ],
)
def test_allocate_session_time_exact_20_60_20_split(
    duration_minutes: Literal[10, 15, 20, 30],
    expected_warmup: int,
    expected_production: int,
    expected_feedback: int,
    expected_cap: int,
) -> None:
    """Verify 10/15/20/30 minute sessions split strictly into 20%/60%/20% with cap in {2,3,4,5}."""
    allocation = allocate_session_time(duration_minutes)

    total_expected = duration_minutes * 60
    assert allocation.duration_minutes == duration_minutes
    assert allocation.total_seconds == total_expected
    assert allocation.warmup_seconds == expected_warmup
    assert allocation.production_seconds == expected_production
    assert allocation.feedback_seconds == expected_feedback
    assert (
        allocation.warmup_seconds + allocation.production_seconds + allocation.feedback_seconds
        == total_expected
    )
    assert allocation.warmup_seconds / total_expected == pytest.approx(0.20)
    assert allocation.production_seconds / total_expected == pytest.approx(0.60)
    assert allocation.feedback_seconds / total_expected == pytest.approx(0.20)
    assert allocation.warmup_item_cap == expected_cap
    assert allocation.warmup_item_cap in {2, 3, 4, 5}


@pytest.mark.parametrize("invalid_duration", [5, 12, 25, 45, 0, -10])
def test_allocate_session_time_rejects_unsupported_durations(invalid_duration: int) -> None:
    """Unsupported durations must raise ValueError instead of silently distorting ratios."""
    with pytest.raises(ValueError, match="Unsupported session duration"):
        allocate_session_time(invalid_duration)  # type: ignore[arg-type]
