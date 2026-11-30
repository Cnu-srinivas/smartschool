"""User account management.

Rules:
- usernames and emails are unique (case-insensitive);
- only a super admin may create, modify or reset the password of a super admin account,
  or assign the super admin role;
- a non-superadmin can only assign roles whose permissions they hold (no escalation);
- you cannot deactivate or delete your own account, nor the last active super admin;
- deactivating, deleting or resetting a password revokes the user's refresh tokens.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.security import hash_password, password_policy_errors
from app.modules.auth import repository as auth_repo
from app.modules.roles import service as role_service
from app.modules.roles.schemas import RoleBrief
from app.modules.users import repository as repo
from app.modules.users.models import User, UserType
from app.modules.users.schemas import AdminPasswordReset, UserCreate, UserRead, UserUpdate

SORTABLE = {
    "username": User.username,
    "created_at": User.created_at,
    "last_login_at": User.last_login_at,
    "id": User.id,
}
AUDITED_FIELDS = ("email", "role_id", "staff_id", "is_active")


def ensure_password_ok(password: str, username: str | None) -> None:
    problems = password_policy_errors(password, username=username)
    if problems:
        raise ValidationFailed(problems[0], code="weak_password", details={"password": problems})


def to_read(user: User, full_name: str) -> UserRead:
    return UserRead(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=full_name,
        user_type=user.user_type,
        role=RoleBrief.model_validate(user.role) if user.role else None,
        staff_id=user.staff_id,
        student_id=user.student_id,
        guardian_id=user.guardian_id,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


async def read_user(db: AsyncSession, user: User) -> UserRead:
    names = await repo.full_names(db, [user])
    return to_read(user, names[user.id])


async def get_or_404(db: AsyncSession, user_id: int) -> User:
    user = await repo.get(db, user_id)
    if user is None:
        raise NotFound("User not found")
    return user


def ensure_can_manage(actor: CurrentUser, target: User) -> None:
    if target.is_superadmin and not actor.is_superadmin:
        raise PermissionDenied("Only a super admin can manage a super admin account")


async def list_users(
    db: AsyncSession,
    params: PageParams,
    *,
    user_type: UserType | None = None,
    is_active: bool | None = None,
    role_id: int | None = None,
) -> Page[UserRead]:
    stmt = repo.list_stmt(
        search=params.search, user_type=user_type, is_active=is_active, role_id=role_id
    )
    stmt = apply_sort(stmt, params.sort, SORTABLE, [User.id])
    users, total = await paginate(db, stmt, params)
    names = await repo.full_names(db, users)
    return Page[UserRead](
        items=[to_read(u, names[u.id]) for u in users],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _check_unique(
    db: AsyncSession, username: str | None, email: str | None, uid: int | None
) -> None:
    if username and await repo.username_taken(db, username):
        raise Conflict("This username is already taken", details={"field": "username"})
    if email and await repo.email_taken(db, email, exclude_id=uid):
        raise Conflict("This email is already used by another account", details={"field": "email"})


async def _check_staff_link(db: AsyncSession, staff_id: int, uid: int | None) -> None:
    if await repo.get_staff(db, staff_id) is None:
        raise ValidationFailed("Staff member not found", details={"field": "staff_id"})
    if await repo.staff_link_taken(db, staff_id, uid):
        raise Conflict(
            "This staff member already has a login account", details={"field": "staff_id"}
        )


async def create_user(
    db: AsyncSession,
    actor: CurrentUser | None,
    *,
    username: str,
    password: str,
    user_type: UserType,
    email: str | None = None,
    role_id: int | None = None,
    staff_id: int | None = None,
    student_id: int | None = None,
    guardian_id: int | None = None,
    must_change_password: bool = False,
) -> User:
    """Create any kind of account (reused by the students module for portal logins).

    Adds the user and an audit row to the session; the caller commits.
    """
    ensure_password_ok(password, username)
    await _check_unique(db, username, email, None)
    if staff_id is not None:
        await _check_staff_link(db, staff_id, None)
    if role_id is not None:
        role = await role_service.get_or_404(db, role_id)
        if actor is not None:
            role_service.ensure_can_assign(actor, role)
    user = User(
        username=username,
        email=email,
        password_hash=hash_password(password),
        user_type=user_type,
        role_id=role_id,
        staff_id=staff_id,
        student_id=student_id,
        guardian_id=guardian_id,
        must_change_password=must_change_password,
        password_changed_at=utcnow(),
    )
    db.add(user)
    await db.flush()
    await db.refresh(user, attribute_names=["role"])
    await audit.record(
        db,
        actor,
        "create",
        "user",
        user.id,
        {"username": username, "user_type": user_type, "role_id": role_id, "staff_id": staff_id},
    )
    return user


async def create_staff_account(db: AsyncSession, actor: CurrentUser, data: UserCreate) -> UserRead:
    user = await create_user(
        db,
        actor,
        username=data.username,
        password=data.password,
        user_type=UserType.STAFF,
        email=str(data.email) if data.email else None,
        role_id=data.role_id,
        staff_id=data.staff_id,
        must_change_password=data.must_change_password,
    )
    await db.commit()
    return await read_user(db, user)


async def _ensure_not_last_superadmin(db: AsyncSession, target: User) -> None:
    if target.is_superadmin and target.is_active and await repo.count_active_superadmins(db) <= 1:
        raise Conflict("The last active super admin cannot be removed", code="last_superadmin")


async def update_user(
    db: AsyncSession, actor: CurrentUser, user_id: int, data: UserUpdate
) -> UserRead:
    user = await get_or_404(db, user_id)
    ensure_can_manage(actor, user)
    changes = data.model_dump(exclude_unset=True)
    if "email" in changes and changes["email"] is not None:
        changes["email"] = str(changes["email"])
        await _check_unique(db, None, changes["email"], user.id)
    if changes.get("role_id") is not None and changes["role_id"] != user.role_id:
        if user.user_type is not UserType.STAFF:
            raise ValidationFailed("Only staff accounts have roles", details={"field": "role_id"})
        role = await role_service.get_or_404(db, changes["role_id"])
        role_service.ensure_can_assign(actor, role)
        if not role.is_superadmin:
            await _ensure_not_last_superadmin(db, user)
    if changes.get("staff_id") is not None and changes["staff_id"] != user.staff_id:
        if user.user_type is not UserType.STAFF:
            raise ValidationFailed(
                "Only staff accounts link to staff", details={"field": "staff_id"}
            )
        await _check_staff_link(db, changes["staff_id"], user.id)
    if changes.get("is_active") is False:
        if user.id == actor.id:
            raise Conflict("You cannot deactivate your own account")
        await _ensure_not_last_superadmin(db, user)
        await auth_repo.revoke_all_for_user(db, user.id, "deactivated")
    before = audit.snapshot(user, AUDITED_FIELDS)
    for field, value in changes.items():
        setattr(user, field, value)
    await db.flush()
    await db.refresh(user, attribute_names=["role"])
    await audit.record(
        db, actor, "update", "user", user.id, audit.diff(before, audit.snapshot(user, before))
    )
    await db.commit()
    return await read_user(db, user)


async def admin_reset_password(
    db: AsyncSession, actor: CurrentUser, user_id: int, data: AdminPasswordReset
) -> None:
    user = await get_or_404(db, user_id)
    ensure_can_manage(actor, user)
    ensure_password_ok(data.new_password, user.username)
    set_password(user, data.new_password, must_change=data.must_change_password)
    await auth_repo.revoke_all_for_user(db, user.id, "password_reset_by_admin")
    await audit.record(db, actor, "reset_password", "user", user.id, {"by_admin": True})
    await db.commit()


def set_password(user: User, new_password: str, *, must_change: bool = False) -> datetime:
    now = utcnow()
    user.password_hash = hash_password(new_password)
    user.password_changed_at = now
    user.must_change_password = must_change
    return now


async def delete_user(db: AsyncSession, actor: CurrentUser, user_id: int) -> None:
    user = await get_or_404(db, user_id)
    ensure_can_manage(actor, user)
    if user.id == actor.id:
        raise Conflict("You cannot delete your own account")
    await _ensure_not_last_superadmin(db, user)
    user.is_active = False
    user.soft_delete()
    await auth_repo.revoke_all_for_user(db, user.id, "deleted")
    await audit.record(db, actor, "delete", "user", user.id, {"username": user.username})
    await db.commit()
