"""Role management rules.

- The superadmin role is immutable (no rename, permission change, deactivation or delete).
- System roles cannot be renamed or deleted.
- No escalation: a non-superadmin may only add or remove permissions they hold themselves.
- Roles with users cannot be deleted.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import delete_or_conflict
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.permissions import CATALOG, all_permission_keys
from app.modules.roles import repository as repo
from app.modules.roles.models import Role
from app.modules.roles.schemas import (
    CatalogModule,
    CatalogResource,
    RoleBrief,
    RoleCreate,
    RoleRead,
    RoleUpdate,
)

SORTABLE = {"name": Role.name, "id": Role.id, "created_at": Role.created_at}


def role_permission_keys(role: Role) -> set[str]:
    return set(all_permission_keys()) if role.is_superadmin else role.permission_keys


def to_read(role: Role, user_count: int = 0) -> RoleRead:
    return RoleRead(
        id=role.id,
        name=role.name,
        description=role.description,
        is_system=role.is_system,
        is_superadmin=role.is_superadmin,
        is_active=role.is_active,
        permissions=sorted(role_permission_keys(role)),
        user_count=user_count,
    )


def catalog() -> list[CatalogModule]:
    return [
        CatalogModule(
            key=m.key,
            label=m.label,
            is_core=m.is_core,
            resources=[
                CatalogResource(
                    key=r.key,
                    label=r.label,
                    actions=[a.value for a in r.actions],
                    permissions=r.permission_keys(),
                )
                for r in m.resources
            ],
        )
        for m in CATALOG
    ]


def validate_keys(keys: list[str]) -> set[str]:
    wanted = set(keys)
    unknown = sorted(wanted - all_permission_keys())
    if unknown:
        raise ValidationFailed("Unknown permission keys", details={"unknown": unknown})
    return wanted


def ensure_no_escalation(actor: CurrentUser, added: set[str], removed: set[str]) -> None:
    if actor.is_superadmin:
        return
    beyond = sorted((added | removed) - actor.permissions)
    if beyond:
        raise PermissionDenied(
            "You can only grant or revoke permissions you hold yourself",
            code="privilege_escalation",
            details={"permissions": beyond},
        )


def ensure_can_assign(actor: CurrentUser, role: Role) -> None:
    """A user may assign a role only if it grants nothing beyond their own permissions."""
    if actor.is_superadmin:
        return
    if role.is_superadmin:
        raise PermissionDenied("Only a super admin can assign the super admin role")
    ensure_no_escalation(actor, role_permission_keys(role), set())


async def get_or_404(db: AsyncSession, role_id: int) -> Role:
    role = await repo.get(db, role_id)
    if role is None:
        raise NotFound("Role not found")
    return role


async def list_roles(db: AsyncSession, params: PageParams) -> Page[RoleRead]:
    stmt = apply_sort(repo.list_stmt(params.search), params.sort, SORTABLE, [Role.id])
    roles, total = await paginate(db, stmt, params)
    counts = await repo.user_counts(db, (r.id for r in roles))
    return Page[RoleRead](
        items=[to_read(r, counts.get(r.id, 0)) for r in roles],
        total=total,
        page=params.page,
        size=params.size,
    )


async def list_role_options(
    db: AsyncSession, params: PageParams, *, active_only: bool = False
) -> Page[RoleBrief]:
    """Light list (id, name) for pickers and filters (role:view or user_account:view)."""
    stmt = repo.list_stmt(params.search)
    if active_only:
        stmt = stmt.where(Role.is_active.is_(True))
    stmt = apply_sort(stmt, params.sort, SORTABLE, [Role.name, Role.id])
    roles, total = await paginate(db, stmt, params)
    return Page[RoleBrief](
        items=[RoleBrief.model_validate(r) for r in roles],
        total=total,
        page=params.page,
        size=params.size,
    )


async def read_role(db: AsyncSession, role_id: int) -> RoleRead:
    role = await get_or_404(db, role_id)
    counts = await repo.user_counts(db, [role.id])
    return to_read(role, counts.get(role.id, 0))


async def _ensure_unique_name(db: AsyncSession, name: str, exclude_id: int | None = None) -> None:
    existing = await repo.get_by_name(db, name)
    if existing is not None and existing.id != exclude_id:
        raise Conflict("A role with this name already exists", details={"name": name})


async def create_role(db: AsyncSession, actor: CurrentUser, data: RoleCreate) -> RoleRead:
    await _ensure_unique_name(db, data.name)
    keys = validate_keys(data.permissions)
    ensure_no_escalation(actor, keys, set())
    role = Role(name=data.name, description=data.description)
    db.add(role)
    await db.flush()
    await repo.replace_permissions(db, role, await repo.permissions_by_keys(db, keys))
    await audit.record(
        db, actor, "create", "role", role.id, {"name": role.name, "permissions": sorted(keys)}
    )
    await db.commit()
    return to_read(role)


def _ensure_mutable(role: Role) -> None:
    if role.is_superadmin:
        raise PermissionDenied("The super admin role cannot be modified", code="role_protected")


async def update_role(
    db: AsyncSession, actor: CurrentUser, role_id: int, data: RoleUpdate
) -> RoleRead:
    role = await get_or_404(db, role_id)
    _ensure_mutable(role)
    changes = data.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] != role.name:
        if role.is_system:
            raise Conflict("System roles cannot be renamed", code="role_protected")
        await _ensure_unique_name(db, changes["name"], exclude_id=role.id)
    if changes.get("is_active") is False and role.is_system:
        raise Conflict("System roles cannot be deactivated", code="role_protected")
    before = audit.snapshot(role, changes)
    for field, value in changes.items():
        setattr(role, field, value)
    await audit.record(
        db, actor, "update", "role", role.id, audit.diff(before, audit.snapshot(role, changes))
    )
    await db.commit()
    return await read_role(db, role.id)


async def set_permissions(
    db: AsyncSession, actor: CurrentUser, role_id: int, keys: list[str]
) -> RoleRead:
    role = await get_or_404(db, role_id)
    _ensure_mutable(role)
    wanted = validate_keys(keys)
    current = role.permission_keys
    added, removed = wanted - current, current - wanted
    ensure_no_escalation(actor, added, removed)
    await repo.replace_permissions(db, role, await repo.permissions_by_keys(db, wanted))
    await audit.record(
        db,
        actor,
        "update_permissions",
        "role",
        role.id,
        {"added": sorted(added), "removed": sorted(removed)},
    )
    await db.commit()
    return await read_role(db, role.id)


async def delete_role(db: AsyncSession, actor: CurrentUser, role_id: int) -> None:
    role = await get_or_404(db, role_id)
    _ensure_mutable(role)
    if role.is_system:
        raise Conflict("System roles cannot be deleted", code="role_protected")
    counts = await repo.user_counts(db, [role.id])
    if counts.get(role.id):
        raise Conflict(
            "This role is assigned to users; reassign them first",
            code="in_use",
            details={"user_count": counts[role.id]},
        )
    name = role.name
    await delete_or_conflict(db, role, "This role is still referenced")
    await audit.record(db, actor, "delete", "role", role_id, {"name": name})
    await db.commit()
