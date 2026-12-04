"""MongoDB AsyncMongoClient lifecycle manager and idempotent multi-user seeding."""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime
from uuid import uuid4

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from core.clock import ClockPort, SystemClock
from core.config import Settings
from features.auth.schemas import UserDocument, normalize_username
from features.auth.security import hash_password
from features.memory_rag.repository import MemoryRAGRepositoryPort, MongoVectorRAGRepository
from features.session_orch.gamification import DEFAULT_DAILY_GOAL_XP

logger = logging.getLogger(__name__)

_INITIAL_USERS_SPEC: tuple[tuple[str, str, str], ...] = (
    ("nicolas", "Nicolas", "SEED_NICOLAS_PASSWORD"),
    ("flávia", "Flávia", "SEED_FLAVIA_PASSWORD"),
)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _resolve_repo(
    target: MemoryRAGRepositoryPort | AsyncDatabase[dict[str, object]],
) -> MemoryRAGRepositoryPort:
    if isinstance(target, AsyncDatabase):
        return MongoVectorRAGRepository(target)
    return target


class MongoDatabaseManager:
    """Manages native pymongo AsyncMongoClient connection lifecycle."""

    def __init__(self, settings: Settings) -> None:
        self._settings: Settings = settings
        self._client: AsyncMongoClient[dict[str, object]] | None = None

    @property
    def client(self) -> AsyncMongoClient[dict[str, object]]:
        """Return active AsyncMongoClient or raise if not connected."""
        if self._client is None:
            raise RuntimeError("MongoDatabaseManager is not connected. Call connect() first.")
        return self._client

    @property
    def db(self) -> AsyncDatabase[dict[str, object]]:
        """Return configured AsyncDatabase handle."""
        return self.client[self._settings.mongodb_db_name]

    def connect(self) -> None:
        """Initialize the native AsyncMongoClient pool."""
        if self._client is None:
            self._client = AsyncMongoClient(
                self._settings.mongodb_uri,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
            )

    async def ping(self) -> bool:
        """Verify MongoDB reachability using the admin ping command."""
        if self._client is None:
            self.connect()
        try:
            result = await self.client.admin.command("ping")
            return bool(result.get("ok"))
        except PyMongoError as exc:
            logger.warning("MongoDB ping failed: %s", exc)
            return False

    async def close(self) -> None:
        """Close the underlying AsyncMongoClient cleanly."""
        if self._client is not None:
            await self._client.close()
            self._client = None


def _resolve_seed_password(env_var: str, settings: Settings | None) -> str:
    if settings is not None:
        from_settings = str(getattr(settings, env_var.lower(), "") or "").strip()
        if from_settings:
            return from_settings
    return os.environ.get(env_var, "").strip()


async def seed_initial_users(
    target: MemoryRAGRepositoryPort | AsyncDatabase[dict[str, object]],
    *,
    clock: ClockPort | None = None,
    settings: Settings | None = None,
) -> dict[str, int]:
    """Idempotently create initial learner accounts when seed passwords are configured."""
    repo = _resolve_repo(target)
    active_clock: ClockPort = clock or SystemClock()
    now_utc = _ensure_utc(active_clock.now_utc())

    seeded_users = 0
    skipped_users = 0

    for username, display_name, env_var in _INITIAL_USERS_SPEC:
        normalized = normalize_username(username)
        existing = await repo.get_user_by_username_normalized(normalized)
        if existing is not None:
            skipped_users += 1
            continue

        raw_password = _resolve_seed_password(env_var, settings)
        if not raw_password:
            logger.warning(
                "Skipping seed for user '%s': %s is not configured.",
                normalized,
                env_var,
            )
            skipped_users += 1
            continue

        user_id = uuid4()
        user_doc = UserDocument(
            user_id=user_id,
            username=username,
            username_normalized=normalized,
            display_name=display_name,
            password_hash=hash_password(raw_password),
            onboarding_completed=False,
            cefr_band=None,
            timezone="America/Sao_Paulo",
            cefr_profile=None,
            cognitive_profile="standard",
            created_at=now_utc,
            updated_at=now_utc,
        )
        await repo.upsert_user_profile(user_id, user_doc.model_dump(mode="python"))

        if await repo.get_gamification(user_id) is None:
            await repo.upsert_gamification(
                user_id,
                {
                    "user_id": str(user_id),
                    "current_streak_days": 0,
                    "longest_streak_days": 0,
                    "total_xp": 0,
                    "daily_xp_today": 0,
                    "daily_goal_xp": DEFAULT_DAILY_GOAL_XP,
                    "completed_today": False,
                    "last_active_local_date": None,
                },
            )
        seeded_users += 1

    return {"seeded_users": seeded_users, "skipped_users": skipped_users}


async def reset_and_seed_users(
    target: MemoryRAGRepositoryPort | AsyncDatabase[dict[str, object]],
    *,
    clock: ClockPort | None = None,
    settings: Settings | None = None,
) -> dict[str, object]:
    """Wipe all user/legacy collections across the database and re-seed clean accounts."""
    repo = _resolve_repo(target)
    deleted_counts = await repo.reset_all_user_data()
    seeded_counts = await seed_initial_users(repo, clock=clock, settings=settings)
    return {
        "deleted": deleted_counts,
        "seeded": seeded_counts,
    }


__all__ = [
    "MongoDatabaseManager",
    "reset_and_seed_users",
    "seed_initial_users",
]
