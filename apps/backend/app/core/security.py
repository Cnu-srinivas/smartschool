"""Password hashing (Argon2), JWT access tokens and opaque-token helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pwdlib.hashers.bcrypt import BcryptHasher

from app.core.config import get_settings

ACCESS_TOKEN_TYPE = "access"


@lru_cache
def _password_hasher() -> PasswordHash:
    # Argon2 hashes new passwords. Bcrypt only verifies hashes migrated from the legacy app;
    # verify_and_update() re-hashes them to Argon2 on the next successful login.
    return PasswordHash((Argon2Hasher(), BcryptHasher()))


def hash_password(password: str) -> str:
    return _password_hasher().hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher().verify(password, password_hash)
    except Exception:  # malformed hash -> treat as mismatch
        return False


def verify_and_update_password(password: str, password_hash: str) -> tuple[bool, str | None]:
    """Verify and, when parameters changed, return a fresh hash to store."""
    try:
        return _password_hasher().verify_and_update(password, password_hash)
    except Exception:
        return False, None


@lru_cache
def dummy_password_hash() -> str:
    """Hash verified when a user does not exist, so timing does not reveal existence."""
    return hash_password(secrets.token_urlsafe(16))


def burn_password_check(password: str) -> None:
    verify_password(password, dummy_password_hash())


# --- Access tokens (JWT) -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: int
    jti: str
    issued_at: datetime
    expires_at: datetime


class InvalidTokenError(Exception):
    pass


def create_access_token(user_id: int, *, extra: dict[str, Any] | None = None) -> tuple[str, int]:
    """Return ``(token, expires_in_seconds)``."""
    settings = get_settings()
    now = datetime.now(UTC)
    lifetime = timedelta(minutes=settings.access_token_expire_minutes)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "nbf": now,
        "exp": now + lifetime,
        "jti": uuid.uuid4().hex,
        "typ": ACCESS_TOKEN_TYPE,
    }
    if extra:
        payload.update({k: v for k, v in extra.items() if k not in payload})
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, int(lifetime.total_seconds())


def decode_access_token(token: str) -> AccessTokenClaims:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["exp", "iat", "sub", "jti", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc
    if payload.get("typ") != ACCESS_TOKEN_TYPE:
        raise InvalidTokenError("wrong token type")
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise InvalidTokenError("invalid subject") from exc
    return AccessTokenClaims(
        user_id=user_id,
        jti=str(payload["jti"]),
        issued_at=datetime.fromtimestamp(int(payload["iat"]), tz=UTC),
        expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=UTC),
    )


# --- Opaque tokens (refresh, password reset) ---------------------------------------------


def generate_opaque_token(nbytes: int = 48) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """SHA-256 hex digest. Opaque tokens have high entropy, so a fast hash is appropriate."""
    return hashlib.sha256(token.encode()).hexdigest()


# --- HMAC signatures (signed URLs) -------------------------------------------------------


def sign_value(value: str) -> str:
    return hmac.new(get_settings().signing_secret, value.encode(), hashlib.sha256).hexdigest()


def verify_signature(value: str, signature: str) -> bool:
    return hmac.compare_digest(sign_value(value), signature)


# --- Password policy ---------------------------------------------------------------------

PASSWORD_MAX_LENGTH = 128


def password_policy_errors(password: str, *, username: str | None = None) -> list[str]:
    """Human-readable problems with ``password`` (empty list = acceptable)."""
    settings = get_settings()
    problems: list[str] = []
    if len(password) < settings.password_min_length:
        problems.append(f"Password must be at least {settings.password_min_length} characters")
    if len(password) > PASSWORD_MAX_LENGTH:
        problems.append(f"Password must be at most {PASSWORD_MAX_LENGTH} characters")
    if not password.strip():
        problems.append("Password cannot be blank")
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        problems.append("Password must contain letters and numbers")
    if username and password.lower() == username.lower():
        problems.append("Password cannot be the same as the username")
    return problems
