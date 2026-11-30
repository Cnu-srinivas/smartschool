from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.roles.models import Permission, Role, RolePermission
from app.modules.users.models import User


def list_stmt(search: str | None) -> Select[Any]:
    stmt = select(Role)
    if search:
        stmt = stmt.where(Role.name.ilike(like_pattern(search), escape="\\"))
    return stmt


async def get(db: AsyncSession, role_id: int) -> Role | None:
    return await db.get(Role, role_id)


async def get_by_name(db: AsyncSession, name: str) -> Role | None:
    result = await db.execute(select(Role).where(func.lower(Role.name) == name.lower()))
    return result.scalar_one_or_none()


async def user_counts(db: AsyncSession, role_ids: Iterable[int]) -> dict[int, int]:
    ids = list(role_ids)
    if not ids:
        return {}
    stmt = (
        select(User.role_id, func.count())
        .where(User.role_id.in_(ids), User.deleted_at.is_(None))
        .group_by(User.role_id)
    )
    return {int(rid): int(n) for rid, n in (await db.execute(stmt)).all() if rid is not None}


async def permissions_by_keys(db: AsyncSession, keys: Iterable[str]) -> list[Permission]:
    pairs = [tuple(k.split(":", 1)) for k in keys]
    if not pairs:
        return []
    all_perms = (await db.execute(select(Permission))).scalars().all()
    wanted = {f"{r}:{a}" for r, a in pairs}
    return [p for p in all_perms if p.key in wanted]


async def replace_permissions(db: AsyncSession, role: Role, permissions: list[Permission]) -> None:
    await db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    db.add_all(RolePermission(role_id=role.id, permission_id=p.id) for p in permissions)
    await db.flush()
    await db.refresh(role, attribute_names=["permissions"])
