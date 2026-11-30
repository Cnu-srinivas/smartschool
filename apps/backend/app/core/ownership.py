"""Portal ownership helpers: which students may a student/parent user see?

Portal services call :func:`ensure_student_access` (or filter by
:func:`accessible_student_ids`) for **every** read. Access failures raise ``NotFound`` so
record existence is not revealed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.modules.core_students.models import Student, StudentGuardian
from app.modules.users.models import UserType

if TYPE_CHECKING:
    from app.core.deps import CurrentUser


async def guardian_student_ids(db: AsyncSession, guardian_id: int) -> list[int]:
    stmt = (
        select(StudentGuardian.student_id)
        .join(Student, Student.id == StudentGuardian.student_id)
        .where(StudentGuardian.guardian_id == guardian_id, Student.deleted_at.is_(None))
        .order_by(StudentGuardian.student_id)
    )
    return list((await db.execute(stmt)).scalars().all())


async def accessible_student_ids(db: AsyncSession, current: CurrentUser) -> frozenset[int]:
    """Students visible to a portal user (empty for staff - staff use RBAC instead)."""
    user = current.user
    if user.user_type is UserType.STUDENT and user.student_id is not None:
        return frozenset({user.student_id})
    if user.user_type is UserType.PARENT and user.guardian_id is not None:
        return frozenset(await guardian_student_ids(db, user.guardian_id))
    return frozenset()


async def ensure_student_access(db: AsyncSession, current: CurrentUser, student_id: int) -> None:
    if student_id not in await accessible_student_ids(db, current):
        raise NotFound("Student not found")
