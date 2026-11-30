from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.modules.auth.models import PasswordResetToken, RefreshToken
from app.modules.users.models import User


async def find_user_for_login(db: AsyncSession, identifier: str) -> User | None:
    """Match username first, then email (both case-insensitive); soft-deleted excluded."""
    ident = identifier.lower()
    stmt = (
        select(User)
        .where(
            User.deleted_at.is_(None),
            or_(func.lower(User.username) == ident, func.lower(User.email) == ident),
        )
        .order_by((func.lower(User.username) == ident).desc(), User.id)
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


# --- Refresh tokens ------------------------------------------------------------------------


async def get_refresh_token_for_update(db: AsyncSession, token_hash: str) -> RefreshToken | None:
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def revoke_family(db: AsyncSession, family_id: str, reason: str) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow(), revoked_reason=reason)
    )


async def revoke_all_for_user(db: AsyncSession, user_id: int, reason: str) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow(), revoked_reason=reason)
    )


# --- Password reset tokens -----------------------------------------------------------------


async def get_reset_token_for_update(
    db: AsyncSession, token_hash: str
) -> PasswordResetToken | None:
    stmt = (
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_hash)
        .with_for_update()
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def invalidate_reset_tokens(db: AsyncSession, user_id: int, when: datetime) -> None:
    await db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None))
        .values(used_at=when)
    )
