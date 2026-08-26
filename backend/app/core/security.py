"""Password hashing and JWT access-token primitives (Phase 8).

Deliberately generic and stateless — no database access, no FastAPI
dependencies. app.auth.service wires this together with the User model;
app.api.deps wires token verification into a FastAPI dependency. Never
log a password, a hash, or a token from here or any caller.
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from passlib.context import CryptContext

from app.core.config import Settings

# Argon2id (passlib's "argon2" scheme defaults to the -id variant) — OWASP's
# current recommendation, and constant-time verification is handled by the
# library itself (never compare hashes with `==`).
_pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")

_TOKEN_TYPE = "access"


def hash_password(password: str) -> str:
    return _pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return _pwd_context.verify(plain_password, hashed_password)


def create_access_token(*, user_id: uuid.UUID, settings: Settings) -> tuple[str, int]:
    """Returns (token, expires_in_seconds)."""
    now = datetime.now(timezone.utc)
    expires_in = settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": _TOKEN_TYPE,
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, expires_in


class TokenError(Exception):
    """Base for all token-decoding failures — never carries the raw token."""


class TokenExpiredError(TokenError):
    pass


class TokenInvalidError(TokenError):
    pass


def decode_access_token(token: str, *, settings: Settings) -> uuid.UUID:
    """Returns the user id encoded in a valid, unexpired access token.

    Raises TokenExpiredError / TokenInvalidError — never leaks the JWT
    library's own exception details to callers outside this module.
    """
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpiredError("Access token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenInvalidError("Access token is invalid") from exc

    if payload.get("type") != _TOKEN_TYPE:
        raise TokenInvalidError("Token is not an access token")

    sub = payload.get("sub")
    try:
        return uuid.UUID(str(sub))
    except (ValueError, TypeError) as exc:
        raise TokenInvalidError("Access token subject is not a valid user id") from exc
