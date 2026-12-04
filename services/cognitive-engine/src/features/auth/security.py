"""Argon2id password hashing and HS256 JWT token issuance/verification."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from core.config import Settings
from core.exceptions import AuthenticationError

_PASSWORD_HASHER = PasswordHasher()


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash in constant time."""
    if not password or not password_hash:
        return False
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(
    *,
    user_id: UUID,
    username: str,
    settings: Settings,
    now_utc: datetime,
) -> str:
    """Sign an HS256 Bearer JWT carrying sub, username, iat, and exp."""
    issued_at = _ensure_utc(now_utc)
    iat_epoch = int(issued_at.timestamp())
    exp_epoch = iat_epoch + settings.jwt_access_token_ttl_seconds
    payload: dict[str, object] = {
        "sub": str(user_id),
        "username": username,
        "iat": iat_epoch,
        "exp": exp_epoch,
    }
    return jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(
    token: str,
    settings: Settings,
    now_utc: datetime,
) -> UUID:
    """Verify JWT signature and validate expiration deterministically against now_utc."""
    if not token or not token.strip():
        raise AuthenticationError("Authentication token is missing.")

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"verify_exp": False, "require": ["sub", "exp", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid or malformed authentication token.") from exc

    exp_raw = payload.get("exp")
    if isinstance(exp_raw, bool) or not isinstance(exp_raw, (int, float)):
        raise AuthenticationError("Invalid authentication token expiration claim.")

    now_epoch = _ensure_utc(now_utc).timestamp()
    if float(exp_raw) <= now_epoch:
        raise AuthenticationError("Authentication token has expired.")

    sub_raw = payload.get("sub")
    if not isinstance(sub_raw, str):
        raise AuthenticationError("Authentication token subject is missing.")

    try:
        return UUID(sub_raw)
    except ValueError as exc:
        raise AuthenticationError("Authentication token subject is invalid.") from exc


__all__ = [
    "create_access_token",
    "decode_access_token",
    "hash_password",
    "verify_password",
]
