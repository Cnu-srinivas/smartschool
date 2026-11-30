"""Multi-class queries (no business rules). Other modules use the public helpers through
``app.modules.students.service`` (``list_class_section_members``) or ``multi_class.service``."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.core_students.models import Enrollment, Student
from app.modules.multi_class.models import MultiClassEnrollment


def extra_student_ids_stmt(class_section_id: int, academic_year_id: int | None) -> Select[Any]:
    stmt = select(MultiClassEnrollment.student_id).where(
        MultiClassEnrollment.class_section_id == class_section_id
    )
    if academic_year_id is not None:
        stmt = stmt.where(MultiClassEnrollment.academic_year_id == academic_year_id)
    return stmt


async def extra_student_ids(
    db: AsyncSession, class_section_id: int, academic_year_id: int
) -> list[int]:
    rows = await db.execute(extra_student_ids_stmt(class_section_id, academic_year_id))
    return sorted(set(rows.scalars()))


async def extra_primary_enrollment_ids(
    db: AsyncSession, class_section_id: int, academic_year_id: int | None
) -> set[int]:
    """Primary enrollment ids (same year) of the class-section's multi-class students."""
    stmt = (
        select(Enrollment.id)
        .join(
            MultiClassEnrollment,
            and_(
                MultiClassEnrollment.student_id == Enrollment.student_id,
                MultiClassEnrollment.academic_year_id == Enrollment.academic_year_id,
            ),
        )
        .where(
            MultiClassEnrollment.class_section_id == class_section_id,
            Enrollment.class_section_id != class_section_id,
        )
    )
    if academic_year_id is not None:
        stmt = stmt.where(Enrollment.academic_year_id == academic_year_id)
    return set((await db.execute(stmt)).scalars())


async def extras_for(
    db: AsyncSession, academic_year_id: int, student_ids: Iterable[int]
) -> dict[int, list[MultiClassEnrollment]]:
    ids = list(student_ids)
    out: dict[int, list[MultiClassEnrollment]] = {i: [] for i in ids}
    if not ids:
        return out
    stmt = (
        select(MultiClassEnrollment)
        .where(
            MultiClassEnrollment.academic_year_id == academic_year_id,
            MultiClassEnrollment.student_id.in_(ids),
        )
        .order_by(MultiClassEnrollment.id)
    )
    for row in (await db.execute(stmt)).scalars():
        out[row.student_id].append(row)
    return out


def students_stmt(
    academic_year_id: int,
    search: str | None,
    class_section_id: int | None,
    only_multi_class: bool,
) -> Select[Any]:
    """Students enrolled in the year (with their primary enrollment)."""
    has_extra = exists().where(
        MultiClassEnrollment.student_id == Student.id,
        MultiClassEnrollment.academic_year_id == academic_year_id,
    )
    stmt = (
        select(Student, Enrollment)
        .join(
            Enrollment,
            and_(
                Enrollment.student_id == Student.id,
                Enrollment.academic_year_id == academic_year_id,
            ),
        )
        .where(Student.deleted_at.is_(None))
    )
    if only_multi_class:
        stmt = stmt.where(has_extra)
    if class_section_id is not None:
        in_extra = exists().where(
            MultiClassEnrollment.student_id == Student.id,
            MultiClassEnrollment.academic_year_id == academic_year_id,
            MultiClassEnrollment.class_section_id == class_section_id,
        )
        stmt = stmt.where(or_(Enrollment.class_section_id == class_section_id, in_extra))
    if search:
        pattern = like_pattern(search)
        full_name = func.concat_ws(" ", Student.first_name, Student.middle_name, Student.last_name)
        stmt = stmt.where(
            or_(
                Student.admission_no.ilike(pattern, escape="\\"),
                full_name.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def existing(
    db: AsyncSession, student_id: int, academic_year_id: int, class_section_id: int
) -> MultiClassEnrollment | None:
    stmt = select(MultiClassEnrollment).where(
        MultiClassEnrollment.student_id == student_id,
        MultiClassEnrollment.academic_year_id == academic_year_id,
        MultiClassEnrollment.class_section_id == class_section_id,
    )
    return (await db.execute(stmt)).scalar_one_or_none()
