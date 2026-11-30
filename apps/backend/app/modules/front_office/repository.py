"""Front office queries (no business rules)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.core_academics.models import ClassSection, SchoolClass, Section
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, Student
from app.modules.files.models import StoredFile
from app.modules.front_office.models import (
    EnquiryStatus,
    FrontOfficeComplaint,
    FrontOfficeEnquiry,
    FrontOfficeEnquiryFollowUp,
    FrontOfficeVisitor,
)
from app.modules.users.models import User


def ilike(column: Any, term: str) -> ColumnElement[bool]:
    result: ColumnElement[bool] = column.ilike(like_pattern(term), escape="\\")
    return result


def search_any(term: str | None, *columns: Any) -> ColumnElement[bool] | None:
    if not term:
        return None
    return or_(*(ilike(c, term) for c in columns))


def date_range(column: Any, date_from: date | None, date_to: date | None) -> list[Any]:
    clauses: list[Any] = []
    if date_from is not None:
        clauses.append(column >= date_from)
    if date_to is not None:
        clauses.append(column <= date_to)
    return clauses


# --- Bulk name lookups ---------------------------------------------------------------------


async def names_by_id(db: AsyncSession, model: Any, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await db.execute(select(model.id, model.name).where(model.id.in_(wanted)))
    return {row[0]: row[1] for row in rows.all()}


async def staff_names(db: AsyncSession, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = (await db.execute(select(Staff).where(Staff.id.in_(wanted)))).scalars()
    return {s.id: s.full_name for s in rows}


async def usernames(db: AsyncSession, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await db.execute(select(User.id, User.username).where(User.id.in_(wanted)))
    return {row[0]: row[1] for row in rows.all()}


async def files_by_id(db: AsyncSession, ids: Iterable[int | None]) -> dict[int, StoredFile]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = (await db.execute(select(StoredFile).where(StoredFile.id.in_(wanted)))).scalars()
    return {f.id: f for f in rows}


async def students_with_section(
    db: AsyncSession, ids: Iterable[int | None], year_id: int | None
) -> dict[int, tuple[Student, str | None]]:
    """Students by id with their class-section label in ``year_id`` (if enrolled)."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    students = (await db.execute(select(Student).where(Student.id.in_(wanted)))).scalars()
    result: dict[int, tuple[Student, str | None]] = {s.id: (s, None) for s in students}
    if year_id is not None and result:
        stmt = select(Enrollment).where(
            Enrollment.student_id.in_(result), Enrollment.academic_year_id == year_id
        )
        for enrollment in (await db.execute(stmt)).scalars():
            student, _ = result[enrollment.student_id]
            result[enrollment.student_id] = (student, enrollment.class_section.label)
    return result


# --- Usage counts (lookups refuse deletion while used) -------------------------------------


async def count_where(db: AsyncSession, model: Any, *clauses: Any) -> int:
    stmt = select(func.count()).select_from(model).where(model.deleted_at.is_(None), *clauses)
    return int((await db.execute(stmt)).scalar_one())


async def usage_counts(
    db: AsyncSession, refs: list[tuple[Any, Any]], ids: Iterable[int]
) -> dict[int, int]:
    """Sum of live rows referencing each id across ``refs`` (``(model, fk column)`` pairs)."""
    wanted = set(ids)
    counts: dict[int, int] = dict.fromkeys(wanted, 0)
    if not wanted:
        return counts
    for model, column in refs:
        stmt = (
            select(column, func.count())
            .where(column.in_(wanted), model.deleted_at.is_(None))
            .group_by(column)
        )
        for key, n in (await db.execute(stmt)).all():
            counts[key] = counts.get(key, 0) + int(n)
    return counts


# --- Enquiries -----------------------------------------------------------------------------


async def follow_up_stats(
    db: AsyncSession, enquiry_ids: Iterable[int]
) -> dict[int, tuple[int, date | None]]:
    wanted = set(enquiry_ids)
    if not wanted:
        return {}
    stmt = (
        select(
            FrontOfficeEnquiryFollowUp.enquiry_id,
            func.count(),
            func.max(FrontOfficeEnquiryFollowUp.follow_up_date),
        )
        .where(FrontOfficeEnquiryFollowUp.enquiry_id.in_(wanted))
        .group_by(FrontOfficeEnquiryFollowUp.enquiry_id)
    )
    return {row[0]: (int(row[1]), row[2]) for row in (await db.execute(stmt)).all()}


async def latest_follow_up(db: AsyncSession, enquiry_id: int) -> FrontOfficeEnquiryFollowUp | None:
    stmt = (
        select(FrontOfficeEnquiryFollowUp)
        .where(FrontOfficeEnquiryFollowUp.enquiry_id == enquiry_id)
        .order_by(
            FrontOfficeEnquiryFollowUp.follow_up_date.desc(),
            FrontOfficeEnquiryFollowUp.id.desc(),
        )
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def enquiry_status_counts(db: AsyncSession, date_from: date, date_to: date) -> dict[str, int]:
    stmt = (
        select(FrontOfficeEnquiry.status, func.count())
        .where(
            FrontOfficeEnquiry.deleted_at.is_(None),
            FrontOfficeEnquiry.enquiry_date >= date_from,
            FrontOfficeEnquiry.enquiry_date <= date_to,
        )
        .group_by(FrontOfficeEnquiry.status)
    )
    return {status.value: int(n) for status, n in (await db.execute(stmt)).all()}


def open_enquiry_clause() -> ColumnElement[bool]:
    clause: ColumnElement[bool] = FrontOfficeEnquiry.status.in_(
        (EnquiryStatus.ACTIVE, EnquiryStatus.PASSIVE)
    )
    return clause


async def follow_ups_due(db: AsyncSession, today: date) -> int:
    return await count_where(
        db,
        FrontOfficeEnquiry,
        open_enquiry_clause(),
        FrontOfficeEnquiry.next_follow_up_date.is_not(None),
        FrontOfficeEnquiry.next_follow_up_date <= today,
    )


# --- Options -------------------------------------------------------------------------------


def staff_options_stmt(search: str | None) -> Select[Any]:
    stmt = select(Staff).where(Staff.deleted_at.is_(None), Staff.is_active.is_(True))
    clause = search_any(search, Staff.first_name, Staff.last_name, Staff.employee_id)
    if clause is not None:
        stmt = stmt.where(clause)
    return stmt.order_by(Staff.first_name, Staff.last_name, Staff.id)


def class_options_stmt(search: str | None) -> Select[Any]:
    stmt = select(SchoolClass).where(
        SchoolClass.deleted_at.is_(None), SchoolClass.is_active.is_(True)
    )
    if search:
        stmt = stmt.where(ilike(SchoolClass.name, search))
    return stmt.order_by(SchoolClass.sort_order, SchoolClass.name)


def class_section_options_stmt(search: str | None, class_id: int | None) -> Select[Any]:
    stmt = (
        select(ClassSection)
        .join(SchoolClass, SchoolClass.id == ClassSection.class_id)
        .join(Section, Section.id == ClassSection.section_id)
        .where(
            ClassSection.is_active.is_(True),
            SchoolClass.deleted_at.is_(None),
            Section.deleted_at.is_(None),
        )
    )
    if class_id is not None:
        stmt = stmt.where(ClassSection.class_id == class_id)
    if search:
        stmt = stmt.where(
            or_(
                ilike(SchoolClass.name, search),
                ilike(Section.name, search),
                ilike(SchoolClass.name + " - " + Section.name, search),
            )
        )
    return stmt.order_by(SchoolClass.sort_order, SchoolClass.name, Section.name)


def student_options_stmt(
    search: str | None, year_id: int, class_section_id: int | None
) -> Select[Student, Enrollment]:
    stmt = (
        select(Student, Enrollment)
        .join(Enrollment, Enrollment.student_id == Student.id)
        .where(
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
            Enrollment.academic_year_id == year_id,
        )
    )
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    clause = search_any(search, Student.first_name, Student.last_name, Student.admission_no)
    if clause is not None:
        stmt = stmt.where(clause)
    return stmt.order_by(Student.first_name, Student.last_name, Student.id)


# --- Visitors / complaints (staff + student references) ------------------------------------


def visitor_base() -> Select[Any]:
    return select(FrontOfficeVisitor).where(FrontOfficeVisitor.deleted_at.is_(None))


def complaint_base() -> Select[Any]:
    return select(FrontOfficeComplaint).where(FrontOfficeComplaint.deleted_at.is_(None))
