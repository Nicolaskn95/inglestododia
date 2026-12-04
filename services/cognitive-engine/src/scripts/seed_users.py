"""CLI entrypoint to seed initial users or reset & re-seed MongoDB cleanly."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Sequence

from core.config import get_settings
from core.indexes import ensure_indexes
from core.mongo import MongoDatabaseManager, reset_and_seed_users, seed_initial_users
from features.memory_rag.repository import MongoVectorRAGRepository


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.seed_users",
        description="Idempotently seed initial learner accounts (or reset all user data first).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete all documents from all 10 user collections before seeding fresh users.",
    )
    return parser


async def run_seed(*, reset: bool = False) -> dict[str, object]:
    """Connect to configured MongoDB, ensure indexes, and seed (or reset + seed) users."""
    settings = get_settings()
    manager = MongoDatabaseManager(settings)
    manager.connect()
    try:
        if not await manager.ping():
            raise RuntimeError(f"MongoDB unreachable at '{settings.mongodb_uri}'.")
        await ensure_indexes(manager.db)
        repo = MongoVectorRAGRepository(manager.db)
        if reset:
            return await reset_and_seed_users(repo, settings=settings)
        return dict(await seed_initial_users(repo, settings=settings))
    finally:
        await manager.close()


def main(argv: Sequence[str] | None = None) -> int:
    """Parse CLI arguments and run user seeding against MongoDB."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    result = asyncio.run(run_seed(reset=bool(args.reset)))
    print(json.dumps(result, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
