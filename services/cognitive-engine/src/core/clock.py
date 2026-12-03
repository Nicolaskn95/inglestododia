"""Injectable UTC clock abstraction for deterministic scheduling and tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol


class ClockPort(Protocol):
    """Port providing the current UTC timestamp."""

    def now_utc(self) -> datetime:
        """Return timezone-aware current datetime in UTC."""
        ...


class SystemClock:
    """Production clock backed by the operating system UTC clock."""

    def now_utc(self) -> datetime:
        """Return current timezone-aware UTC datetime."""
        return datetime.now(UTC)


class FixedClock:
    """Deterministic clock useful for offline tests and simulations."""

    def __init__(self, initial_utc: datetime) -> None:
        if initial_utc.tzinfo is None:
            initial_utc = initial_utc.replace(tzinfo=UTC)
        self._current: datetime = initial_utc.astimezone(UTC)

    def now_utc(self) -> datetime:
        """Return the currently pinned UTC timestamp."""
        return self._current

    def set_utc(self, target_utc: datetime) -> None:
        """Pin the clock to a specific UTC timestamp."""
        if target_utc.tzinfo is None:
            target_utc = target_utc.replace(tzinfo=UTC)
        self._current = target_utc.astimezone(UTC)

    def advance(self, delta: timedelta) -> datetime:
        """Advance the clock by the specified timedelta and return the new timestamp."""
        self._current = self._current + delta
        return self._current
