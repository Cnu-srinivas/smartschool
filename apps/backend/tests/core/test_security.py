from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.pagination import apply_sort, like_pattern
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    hash_token,
    password_policy_errors,
    verify_password,
)


def test_password_hashing() -> None:
    hashed = hash_password("Correct-Horse-1")
    assert hashed.startswith("$argon2")
    assert verify_password("Correct-Horse-1", hashed)
    assert not verify_password("wrong", hashed)
    assert not verify_password("x", "not-a-hash")


def test_access_token_roundtrip() -> None:
    token, expires_in = create_access_token(42)
    claims = decode_access_token(token)
    assert claims.user_id == 42
    assert expires_in == get_settings().access_token_expire_minutes * 60
    assert len(claims.jti) == 32


def _forge(**overrides: object) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "sub": "1", "iss": s.jwt_issuer, "aud": s.jwt_audience, "iat": now,
        "exp": now + timedelta(minutes=5), "jti": "x", "typ": "access",
    }  # fmt: skip
    payload.update(overrides)
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "someone-else"},
        {"iss": "evil"},
        {"exp": datetime.now(UTC) - timedelta(seconds=5)},
        {"typ": "refresh"},
    ],
)
def test_rejects_invalid_tokens(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidTokenError):
        decode_access_token(_forge(**overrides))


def test_rejects_wrong_signature() -> None:
    token = jwt.encode({"sub": "1"}, "another-secret-0123456789012345678901", algorithm="HS256")
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


def test_token_hash_is_stable() -> None:
    assert hash_token("abc") == hash_token("abc") != hash_token("abd")


def test_password_policy() -> None:
    assert password_policy_errors("Passw0rd-123") == []
    assert password_policy_errors("short1")
    assert password_policy_errors("onlyletters")
    assert password_policy_errors("admin12345", username="ADMIN12345")


def test_sort_whitelist_and_like_escape() -> None:
    from sqlalchemy import column, select

    from app.core.errors import ValidationFailed

    stmt = select(column("a"))
    sorted_stmt = apply_sort(stmt, "-a", {"a": column("a")})
    assert "ORDER BY a DESC" in str(sorted_stmt)
    with pytest.raises(ValidationFailed):
        apply_sort(stmt, "a; DROP TABLE users", {"a": column("a")})
    assert like_pattern("50%_off") == "%50\\%\\_off%"


def test_legacy_bcrypt_hash_verifies_and_is_upgraded_to_argon2() -> None:
    import bcrypt

    from app.core.security import verify_and_update_password

    # The legacy PHP app stored `$2y$` bcrypt hashes; the data migration keeps them.
    legacy = bcrypt.hashpw(b"Legacy#Pass1", bcrypt.gensalt()).decode().replace("$2b$", "$2y$", 1)

    ok, upgraded = verify_and_update_password("Legacy#Pass1", legacy)
    assert ok
    assert upgraded is not None
    assert upgraded.startswith("$argon2")

    assert verify_and_update_password("wrong", legacy) == (False, None)
