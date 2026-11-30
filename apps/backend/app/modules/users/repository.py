from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Guardian, Student
from app.modules.users.models import User, UserType


def list_stmt(
    *,
    search: str | None,
    user_type: UserType | None,
    is_active: bool | None,
    role_id: int | None,
) -> Select[Any]:
    stmt = select(User).where(User.deleted_at.is_(None))
    if user_type is not None:
        stmt = stmt.where(User.user_type == user_type)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if role_id is not None:
        stmt = stmt.where(User.role_id == role_id)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(User.username.ilike(pattern, escape="\\"), User.email.ilike(pattern, escape="\\"))
        )
    return stmt


async def get(db: AsyncSession, user_id: int) -> User | None:
    user = await db.get(User, user_id)
    return None if user is None or user.deleted_at is not None else user


async def username_taken(db: AsyncSession, username: str) -> bool:
    stmt = select(User.id).where(func.lower(User.username) == username.lower())
    return (await db.execute(stmt)).first() is not None


async def email_taken(db: AsyncSession, email: str, exclude_id: int | None = None) -> bool:
    stmt = select(User.id).where(func.lower(User.email) == email.lower())
    if exclude_id is not None:
        stmt = stmt.where(User.id != exclude_id)
    return (await db.execute(stmt)).first() is not None


async def staff_link_taken(db: AsyncSession, staff_id: int, exclude_id: int | None) -> bool:
    stmt = select(User.id).where(User.staff_id == staff_id)
    if exclude_id is not None:
        stmt = stmt.where(User.id != exclude_id)
    return (await db.execute(stmt)).first() is not None


async def get_staff(db: AsyncSession, staff_id: int) -> Staff | None:
    staff = await db.get(Staff, staff_id)
    return None if staff is None or staff.deleted_at is not None else staff


async def count_active_superadmins(db: AsyncSession) -> int:
    from app.modules.roles.models import Role

    stmt = (
        select(func.count())
        .select_from(User)
        .join(Role, Role.id == User.role_id)
        .where(Role.is_superadmin.is_(True), User.is_active.is_(True), User.deleted_at.is_(None))
    )
    return int((await db.execute(stmt)).scalar_one())


async def full_names(db: AsyncSession, users: Iterable[User]) -> dict[int, str]:
    """Display names from the linked staff/student/guardian record (fallback: username)."""
    users = list(users)
    names = {u.id: u.username for u in users}
    staff_ids = {u.staff_id: u.id for u in users if u.staff_id}
    student_ids = {u.student_id: u.id for u in users if u.student_id}
    guardian_ids = {u.guardian_id: u.id for u in users if u.guardian_id}
    if staff_ids:
        for staff in (await db.execute(select(Staff).where(Staff.id.in_(staff_ids)))).scalars():
            names[staff_ids[staff.id]] = staff.full_name
    if student_ids:
        students = select(Student).where(Student.id.in_(student_ids))
        for student in (await db.execute(students)).scalars():
            names[student_ids[student.id]] = student.full_name
    if guardian_ids:
        guardians = select(Guardian).where(Guardian.id.in_(guardian_ids))
        for guardian in (await db.execute(guardians)).scalars():
            names[guardian_ids[guardian.id]] = guardian.display_name
    return names
