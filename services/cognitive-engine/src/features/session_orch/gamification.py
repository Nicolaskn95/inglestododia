"""Consistency XP and local-timezone streak logic for daily practice motivation.

v2 (model p6): the streak tolerates a configurable absence margin for every profile, and
`total_practice_days` counts every local day with any practice — it never decreases.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from features.session_orch.schemas import GamificationSnapshot

XP_SESSION_START: int = 10
XP_WARMUP_GOOD: int = 10
XP_WARMUP_HARD: int = 5
XP_WARMUP_ITEM: int = 15
XP_PRODUCTION_TURN: int = 15
XP_SELF_REPAIR: int = 25
XP_SESSION_COMPLETE: int = 50
DEFAULT_DAILY_GOAL_XP: int = 100


def local_date_str(now_utc: datetime, user_timezone: str) -> str:
    """Return ISO YYYY-MM-DD date string in the user's configured IANA timezone."""
    utc_dt = now_utc.replace(tzinfo=UTC) if now_utc.tzinfo is None else now_utc.astimezone(UTC)
    return utc_dt.astimezone(ZoneInfo(user_timezone)).date().isoformat()


def _parse_iso_date(raw: object) -> date | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _as_non_negative_int(raw: object, default: int = 0) -> int:
    if isinstance(raw, bool):
        return default
    if isinstance(raw, int):
        return max(0, raw)
    return default


def build_gamification_snapshot(
    raw: Mapping[str, object] | None,
    *,
    now_utc: datetime,
    user_timezone: str,
    streak_grace_days: int = 0,
) -> GamificationSnapshot:
    """Project raw persisted gamification state into a timezone-accurate snapshot."""
    today = date.fromisoformat(local_date_str(now_utc, user_timezone))

    if raw is None:
        return GamificationSnapshot(daily_goal_xp=DEFAULT_DAILY_GOAL_XP)

    stored_total_days = _as_non_negative_int(raw.get("total_practice_days"), 0)

    stored_streak = _as_non_negative_int(raw.get("current_streak_days"), 0)
    longest_streak = _as_non_negative_int(raw.get("longest_streak_days"), stored_streak)
    total_xp = _as_non_negative_int(raw.get("total_xp"), 0)
    stored_daily_xp = _as_non_negative_int(raw.get("daily_xp_today"), 0)
    daily_goal_xp = max(1, _as_non_negative_int(raw.get("daily_goal_xp"), DEFAULT_DAILY_GOAL_XP))
    last_active_date = _parse_iso_date(raw.get("last_active_local_date"))

    if stored_total_days == 0 and last_active_date is not None:
        # Legacy documents predate the counter: count at least the last active day.
        stored_total_days = 1
    streak_protected_by_grace = False
    streak_reset_after_absence = False
    if last_active_date is None:
        active_streak = 0
        daily_xp_today = 0
    elif last_active_date == today:
        active_streak = stored_streak
        daily_xp_today = stored_daily_xp
    else:
        gap_days = (today - last_active_date).days
        daily_xp_today = 0
        if gap_days == 1:
            active_streak = stored_streak
        elif 2 <= gap_days <= streak_grace_days and stored_streak > 0:
            active_streak = stored_streak
            streak_protected_by_grace = True
        else:
            active_streak = 0
            streak_reset_after_absence = stored_streak > 0

    return GamificationSnapshot(
        current_streak_days=active_streak,
        longest_streak_days=max(longest_streak, active_streak),
        total_xp=total_xp,
        daily_xp_today=daily_xp_today,
        daily_goal_xp=daily_goal_xp,
        completed_today=daily_xp_today >= daily_goal_xp,
        last_active_local_date=last_active_date.isoformat() if last_active_date else None,
        streak_protected_by_grace=streak_protected_by_grace,
        total_practice_days=stored_total_days,
        highlight_total_days=streak_reset_after_absence,
    )


def apply_consistency_xp(
    snapshot: GamificationSnapshot,
    *,
    xp_delta: int,
    now_utc: datetime,
    user_timezone: str,
    streak_grace_days: int = 0,
) -> GamificationSnapshot:
    """Award consistency XP and update daily streak strictly in the user's local timezone."""
    if xp_delta <= 0:
        return snapshot

    today_str = local_date_str(now_utc, user_timezone)
    today = date.fromisoformat(today_str)
    yesterday = today - timedelta(days=1)
    last_active = _parse_iso_date(snapshot.last_active_local_date)

    is_new_practice_day = last_active != today
    new_total_days = snapshot.total_practice_days + (1 if is_new_practice_day else 0)
    if last_active == today:
        new_streak = max(1, snapshot.current_streak_days)
        new_daily_xp = snapshot.daily_xp_today + xp_delta
    elif last_active == yesterday or (
        last_active is not None
        and snapshot.current_streak_days > 0
        and (
            snapshot.streak_protected_by_grace
            or 2 <= (today - last_active).days <= streak_grace_days
        )
    ):
        new_streak = snapshot.current_streak_days + 1
        new_daily_xp = xp_delta
    else:
        new_streak = 1
        new_daily_xp = xp_delta

    new_longest = max(snapshot.longest_streak_days, new_streak)
    new_total_xp = snapshot.total_xp + xp_delta

    return GamificationSnapshot(
        current_streak_days=new_streak,
        longest_streak_days=new_longest,
        total_xp=new_total_xp,
        daily_xp_today=new_daily_xp,
        daily_goal_xp=snapshot.daily_goal_xp,
        completed_today=new_daily_xp >= snapshot.daily_goal_xp,
        last_active_local_date=today_str,
        streak_protected_by_grace=False,
        total_practice_days=new_total_days,
        highlight_total_days=snapshot.highlight_total_days and new_streak <= 1,
    )
