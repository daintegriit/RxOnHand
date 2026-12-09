"""Password hashing and token minting.

Access and refresh tokens are both JWTs signed with the same key, which makes
the `typ` claim load-bearing: without checking it, a refresh token is an access
token, and the long-lived credential becomes the thing an attacker uses
directly. Every decode states which type it expects.
"""

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Literal

import bcrypt
import jwt

from app.core.config import settings

# bcrypt hashes at most 72 bytes and silently ignores the rest. Rejecting long
# passwords outright is better than truncating them without telling anyone.
MAX_PASSWORD_BYTES = 72

TokenType = Literal["access", "refresh"]


class TokenError(Exception):
    """Invalid, expired, or the wrong type of token."""


def hash_password(raw: str) -> str:
    data = raw.encode("utf-8")
    if len(data) > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password is too long (limit is {MAX_PASSWORD_BYTES} bytes).")
    return bcrypt.hashpw(data, bcrypt.gensalt()).decode("utf-8")


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """A real hash to verify against when the account doesn't exist.

    Computed once, lazily. A hand-written constant risks being malformed, in
    which case checkpw fails immediately and the timing difference it was
    meant to hide comes straight back.
    """
    return hash_password("no-such-account")


def verify_password_or_waste_time(raw: str, hashed: str | None) -> bool:
    """Always spends one bcrypt round, so a missing account and a wrong
    password take the same time. Without this, login enumerates users."""
    if hashed is None:
        bcrypt.checkpw(raw.encode("utf-8")[:MAX_PASSWORD_BYTES], _dummy_hash().encode("utf-8"))
        return False
    return verify_password(raw, hashed)


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(raw.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        # Over-length or malformed input never matched a stored hash anyway.
        return False


def _encode(subject: str, token_type: TokenType, expires: timedelta, **claims: object) -> str:
    payload = {
        "sub": subject,
        "typ": token_type,
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + expires,
        **claims,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(subject: str, role: str) -> str:
    return _encode(
        subject,
        "access",
        timedelta(minutes=settings.access_token_minutes),
        role=role,
    )


def create_refresh_token(subject: str) -> str:
    """Carries no role: roles change, and a refresh must re-read the user row
    rather than re-assert a role captured when the token was minted."""
    return _encode(subject, "refresh", timedelta(days=settings.refresh_token_days))


def decode_token(token: str, expected_type: TokenType) -> dict:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("invalid") from exc

    if payload.get("typ") != expected_type:
        raise TokenError(f"expected a {expected_type} token")
    return payload


def decode_access_token(token: str) -> dict:
    return decode_token(token, "access")
