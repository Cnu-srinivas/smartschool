"""FastAPI dependencies: DB session, authentication, RBAC and the academic-year resolver.

Every endpoint declares its access rule with one of:

- ``Depends(require_permission("student", "view"))`` - staff with that permission
  (superadmins pass every check);
- ``Depends(require_portal_user())`` - a logged-in student or parent (ownership is then
  checked in the service, see ``app.core.ownership``);
- ``Depends(require_superadmin())``;
- ``Depends(get_current_user)`` - any authenticated user.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

import structlog
from fastapi import Depends, Header, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import NotFound, PermissionDenied, Unauthorized, ValidationFailed
from app.core.permissions import Action, all_permission_keys, is_valid_permission, permission_key
from app.core.security import InvalidTokenError, decode_access_token
from app.modules.academic_years.models import AcademicYear
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import User, UserType

DbSession = Annotated[AsyncSession, Depends(get_db)]

_bearer = HTTPBearer(auto_error=False, description="Access token from POST /auth/login")


@dataclass(frozen=True, slots=True)
class CurrentUser:
    """The authenticated user plus their effective permission set."""

    user: User
    permissions: frozenset[str]

    @property
    def id(self) -> int:
        return self.user.id

    @property
    def username(self) -> str:
        return self.user.username

    @property
    def user_type(self) -> UserType:
        return self.user.user_type

    @property
    def is_superadmin(self) -> bool:
        return self.user.is_superadmin

    @property
    def is_staff(self) -> bool:
        return self.user.user_type is UserType.STAFF

    @property
    def is_portal_user(self) -> bool:
        return self.user.user_type in (UserType.STUDENT, UserType.PARENT)

    def has(self, resource: str, action: str | Action) -> bool:
        if not self.is_staff:
            return False
        return self.is_superadmin or permission_key(resource, action) in self.permissions

    def has_key(self, key: str) -> bool:
        resource, _, action = key.partition(":")
        return self.has(resource, action)


def effective_permissions(user: User) -> frozenset[str]:
    if user.user_type is not UserType.STAFF:
        return frozenset()
    if user.is_superadmin:
        return all_permission_keys()
    role = user.role
    if role is None or not role.is_active:
        return frozenset()
    return frozenset(role.permission_keys) & all_permission_keys()


async def load_active_user(db: AsyncSession, user_id: int) -> User | None:
    user = await db.get(User, user_id)
    if user is None or user.deleted_at is not None or not user.is_active:
        return None
    return user


async def get_current_user(
    request: Request,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise Unauthorized()
    try:
        claims = decode_access_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise Unauthorized("Invalid or expired access token", code="invalid_token") from exc
    user = await load_active_user(db, claims.user_id)
    if user is None:
        raise Unauthorized("Invalid or expired access token", code="invalid_token")
    if user.password_changed_at and claims.issued_at < user.password_changed_at.replace(
        microsecond=0
    ):
        raise Unauthorized("Session expired, please log in again", code="invalid_token")
    current = CurrentUser(user=user, permissions=effective_permissions(user))
    request.state.current_user = current
    structlog.contextvars.bind_contextvars(user_id=user.id)
    return current


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


def require_permission(
    resource: str, action: str | Action
) -> Callable[[CurrentUser], Awaitable[CurrentUser]]:
    """Dependency factory. Fails at import time if the key is not in the catalog."""
    if not is_valid_permission(resource, action):
        raise RuntimeError(f"Unknown permission '{resource}:{action}' (see core/permissions.py)")
    key = permission_key(resource, action)

    async def dependency(current: CurrentUserDep) -> CurrentUser:
        if not current.has(resource, action):
            raise PermissionDenied(details={"required": key})
        return current

    dependency.__name__ = f"require_{resource}_{Action(action).value}"
    return dependency


def require_any_permission(*keys: str) -> Callable[[CurrentUser], Awaitable[CurrentUser]]:
    for key in keys:
        resource, _, action = key.partition(":")
        if not is_valid_permission(resource, action):
            raise RuntimeError(f"Unknown permission '{key}'")

    async def dependency(current: CurrentUserDep) -> CurrentUser:
        if not any(current.has_key(k) for k in keys):
            raise PermissionDenied(details={"required_any": list(keys)})
        return current

    return dependency


def require_superadmin() -> Callable[[CurrentUser], Awaitable[CurrentUser]]:
    async def dependency(current: CurrentUserDep) -> CurrentUser:
        if not current.is_superadmin:
            raise PermissionDenied("Only a super admin can perform this action")
        return current

    return dependency


def require_staff_user() -> Callable[[CurrentUser], Awaitable[CurrentUser]]:
    async def dependency(current: CurrentUserDep) -> CurrentUser:
        if not current.is_staff:
            raise PermissionDenied("Staff account required")
        return current

    return dependency


def require_portal_user() -> Callable[[CurrentUser], Awaitable[CurrentUser]]:
    """Students and parents only. Services must still check ownership of every record."""

    async def dependency(current: CurrentUserDep) -> CurrentUser:
        if not current.is_portal_user:
            raise PermissionDenied("Student or parent account required")
        return current

    return dependency


# --- Academic year -------------------------------------------------------------------------


async def get_school_settings_row(db: AsyncSession) -> SchoolSettings | None:
    result = await db.execute(select(SchoolSettings).limit(1))
    return result.scalar_one_or_none()


async def resolve_academic_year(db: AsyncSession, requested_id: int | None) -> AcademicYear:
    """Explicit id if given, else the school's current academic year."""
    if requested_id is not None:
        year = await db.get(AcademicYear, requested_id)
        if year is None:
            raise NotFound("Academic year not found", details={"academic_year_id": requested_id})
        return year
    settings_row = await get_school_settings_row(db)
    if settings_row is None or settings_row.current_academic_year_id is None:
        raise ValidationFailed(
            "No current academic year is configured", code="academic_year_not_configured"
        )
    year = await db.get(AcademicYear, settings_row.current_academic_year_id)
    if year is None:  # pragma: no cover - FK guarantees existence
        raise NotFound("Academic year not found")
    return year


async def get_academic_year(
    db: DbSession,
    academic_year_id: Annotated[
        int | None, Query(ge=1, description="Defaults to the school's current academic year")
    ] = None,
    x_academic_year: Annotated[
        str | None, Header(alias="X-Academic-Year", include_in_schema=False)
    ] = None,
) -> AcademicYear:
    requested = academic_year_id
    if requested is None and x_academic_year:
        try:
            requested = int(x_academic_year)
        except ValueError as exc:
            raise ValidationFailed("X-Academic-Year must be an integer id") from exc
    return await resolve_academic_year(db, requested)


AcademicYearDep = Annotated[AcademicYear, Depends(get_academic_year)]
