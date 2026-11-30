"""Queries for the students module (no business rules)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import (
    Enrollment,
    EnrollmentStatus,
    Guardian,
    Student,
    StudentGuardian,
)
from app.modules.students.models import (
    DisableReason,
    StudentCategory,
    StudentDocument,
    StudentHouse,
    StudentModuleSettings,
    StudentTimelineEntry,
)
from app.modules.users.models import User, UserType


def ilike(column: Any, term: str) -> Any:
    return column.ilike(like_pattern(term), escape="\\")


# --- Lookups -------------------------------------------------------------------------------


def lookup_stmt(model: Any, search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(model).where(model.deleted_at.is_(None))
    if search:
        stmt = stmt.where(ilike(model.name, search))
    if is_active is not None:
        stmt = stmt.where(model.is_active.is_(is_active))
    return stmt


async def get_lookup(db: AsyncSession, model: Any, row_id: int) -> Any:
    row = await db.get(model, row_id)
    return None if row is None or row.deleted_at is not None else row


async def lookup_name_taken(
    db: AsyncSession, model: Any, name: str, exclude_id: int | None = None
) -> bool:
    stmt = select(model.id).where(
        func.lower(model.name) == name.lower(), model.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


LOOKUP_COLUMNS = {
    StudentCategory: Student.category_id,
    StudentHouse: Student.house_id,
    DisableReason: Student.disable_reason_id,
}


async def lookup_usage(db: AsyncSession, model: Any, ids: Iterable[int]) -> dict[int, int]:
    wanted = list(ids)
    if not wanted:
        return {}
    column = LOOKUP_COLUMNS[model]
    stmt = (
        select(column, func.count())
        .where(column.in_(wanted), Student.deleted_at.is_(None))
        .group_by(column)
    )
    return {row[0]: int(row[1]) for row in (await db.execute(stmt)).all()}


async def lookup_by_names(db: AsyncSession, model: Any) -> dict[str, Any]:
    stmt = select(model).where(model.deleted_at.is_(None))
    return {row.name.lower(): row for row in (await db.execute(stmt)).scalars()}


# --- Students --------------------------------------------------------------------------------


async def get_student(db: AsyncSession, student_id: int) -> Student | None:
    student = await db.get(Student, student_id)
    return None if student is None or student.deleted_at is not None else student


async def get_students(db: AsyncSession, ids: Iterable[int]) -> dict[int, Student]:
    wanted = list(ids)
    if not wanted:
        return {}
    stmt = select(Student).where(Student.id.in_(wanted), Student.deleted_at.is_(None))
    return {s.id: s for s in (await db.execute(stmt)).scalars()}


async def admission_no_taken(
    db: AsyncSession, admission_no: str, exclude_id: int | None = None
) -> bool:
    # The DB constraint is on every row (soft-deleted students keep their number).
    stmt = select(Student.id).where(func.lower(Student.admission_no) == admission_no.lower())
    if exclude_id is not None:
        stmt = stmt.where(Student.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def existing_admission_nos(db: AsyncSession, numbers: Iterable[str]) -> set[str]:
    wanted = [n.lower() for n in numbers]
    if not wanted:
        return set()
    stmt = select(func.lower(Student.admission_no)).where(
        func.lower(Student.admission_no).in_(wanted)
    )
    return set((await db.execute(stmt)).scalars())


async def student_email_taken(db: AsyncSession, email: str, exclude_id: int | None = None) -> bool:
    stmt = select(Student.id).where(
        func.lower(Student.email) == email.lower(), Student.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(Student.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


def list_stmt(
    *,
    year_id: int,
    search: str | None,
    status: str,
    class_id: int | None,
    section_id: int | None,
    class_section_id: int | None,
    category_id: int | None,
    house_id: int | None,
    gender: Gender | None,
    guardian_id: int | None,
) -> Select[Any]:
    stmt = (
        select(
            Student,
            Enrollment,
            StudentCategory.name,
            StudentHouse.name,
            DisableReason.name,
            Guardian,
        )
        .outerjoin(
            Enrollment,
            and_(Enrollment.student_id == Student.id, Enrollment.academic_year_id == year_id),
        )
        .outerjoin(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .outerjoin(StudentCategory, StudentCategory.id == Student.category_id)
        .outerjoin(StudentHouse, StudentHouse.id == Student.house_id)
        .outerjoin(DisableReason, DisableReason.id == Student.disable_reason_id)
        .outerjoin(
            StudentGuardian,
            and_(StudentGuardian.student_id == Student.id, StudentGuardian.is_primary.is_(True)),
        )
        .outerjoin(Guardian, Guardian.id == StudentGuardian.guardian_id)
        .where(Student.deleted_at.is_(None))
    )
    if status == "active":
        stmt = stmt.where(Student.is_active.is_(True))
    elif status == "disabled":
        stmt = stmt.where(Student.is_active.is_(False))
    if class_id is not None:
        stmt = stmt.where(ClassSection.class_id == class_id)
    if section_id is not None:
        stmt = stmt.where(ClassSection.section_id == section_id)
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if category_id is not None:
        stmt = stmt.where(Student.category_id == category_id)
    if house_id is not None:
        stmt = stmt.where(Student.house_id == house_id)
    if gender is not None:
        stmt = stmt.where(Student.gender == gender)
    if guardian_id is not None:
        stmt = stmt.where(
            Student.id.in_(
                select(StudentGuardian.student_id).where(StudentGuardian.guardian_id == guardian_id)
            )
        )
    if search:
        full_name = func.concat_ws(" ", Student.first_name, Student.middle_name, Student.last_name)
        stmt = stmt.where(
            or_(
                ilike(Student.admission_no, search),
                ilike(full_name, search),
                ilike(Student.mobile_no, search),
                ilike(Student.email, search),
                ilike(Student.national_id_no, search),
                ilike(Enrollment.roll_no, search),
                ilike(Guardian.guardian_name, search),
                ilike(Guardian.guardian_phone, search),
            )
        )
    return stmt


# --- Guardians ------------------------------------------------------------------------------


async def primary_guardian(db: AsyncSession, student_id: int) -> Guardian | None:
    stmt = (
        select(Guardian)
        .join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id)
        .where(StudentGuardian.student_id == student_id, Guardian.deleted_at.is_(None))
        .order_by(StudentGuardian.is_primary.desc(), StudentGuardian.id)
    )
    return (await db.execute(stmt.limit(1))).scalar_one_or_none()


async def guardian_links(db: AsyncSession, student_id: int) -> list[StudentGuardian]:
    stmt = select(StudentGuardian).where(StudentGuardian.student_id == student_id)
    return list((await db.execute(stmt)).scalars())


async def get_guardian(db: AsyncSession, guardian_id: int) -> Guardian | None:
    guardian = await db.get(Guardian, guardian_id)
    return None if guardian is None or guardian.deleted_at is not None else guardian


async def guardian_children(
    db: AsyncSession, guardian_ids: Iterable[int]
) -> dict[int, list[Student]]:
    ids = list(guardian_ids)
    out: dict[int, list[Student]] = {i: [] for i in ids}
    if not ids:
        return out
    stmt = (
        select(StudentGuardian.guardian_id, Student)
        .join(Student, Student.id == StudentGuardian.student_id)
        .where(StudentGuardian.guardian_id.in_(ids), Student.deleted_at.is_(None))
        .order_by(Student.first_name, Student.id)
    )
    for guardian_id, student in (await db.execute(stmt)).all():
        out[guardian_id].append(student)
    return out


def guardians_stmt(search: str | None) -> Select[Any]:
    stmt = select(Guardian).where(Guardian.deleted_at.is_(None))
    if search:
        stmt = stmt.where(
            or_(
                ilike(Guardian.guardian_name, search),
                ilike(Guardian.father_name, search),
                ilike(Guardian.mother_name, search),
                ilike(Guardian.guardian_phone, search),
                ilike(Guardian.guardian_email, search),
                Guardian.id.in_(
                    select(StudentGuardian.guardian_id)
                    .join(Student, Student.id == StudentGuardian.student_id)
                    .where(
                        or_(
                            ilike(Student.admission_no, search),
                            ilike(
                                func.concat_ws(" ", Student.first_name, Student.last_name), search
                            ),
                        )
                    )
                ),
            )
        )
    return stmt.order_by(Guardian.id.desc())


# --- Logins ----------------------------------------------------------------------------------


async def student_login(db: AsyncSession, student_id: int) -> User | None:
    stmt = select(User).where(
        User.student_id == student_id,
        User.user_type == UserType.STUDENT,
        User.deleted_at.is_(None),
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def guardian_login(db: AsyncSession, guardian_id: int) -> User | None:
    stmt = select(User).where(
        User.guardian_id == guardian_id,
        User.user_type == UserType.PARENT,
        User.deleted_at.is_(None),
    )
    return (await db.execute(stmt)).scalar_one_or_none()


# --- Enrollments -----------------------------------------------------------------------------


async def enrollment_for(db: AsyncSession, student_id: int, year_id: int) -> Enrollment | None:
    stmt = select(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def enrollments_for_year(
    db: AsyncSession, year_id: int, student_ids: Iterable[int]
) -> dict[int, Enrollment]:
    ids = list(student_ids)
    if not ids:
        return {}
    stmt = select(Enrollment).where(
        Enrollment.academic_year_id == year_id, Enrollment.student_id.in_(ids)
    )
    return {e.student_id: e for e in (await db.execute(stmt)).scalars()}


async def enrollment_history(
    db: AsyncSession, student_id: int
) -> list[tuple[Enrollment, AcademicYear]]:
    stmt = (
        select(Enrollment, AcademicYear)
        .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
        .where(Enrollment.student_id == student_id)
        .order_by(AcademicYear.start_date.desc())
    )
    return [(row[0], row[1]) for row in (await db.execute(stmt)).all()]


async def roll_no_taken(
    db: AsyncSession, year_id: int, cs_id: int, roll_no: str, exclude_id: int | None = None
) -> bool:
    stmt = select(Enrollment.id).where(
        Enrollment.academic_year_id == year_id,
        Enrollment.class_section_id == cs_id,
        Enrollment.roll_no == roll_no,
    )
    if exclude_id is not None:
        stmt = stmt.where(Enrollment.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def roll_nos_in(db: AsyncSession, year_id: int, cs_id: int) -> set[str]:
    stmt = select(Enrollment.roll_no).where(
        Enrollment.academic_year_id == year_id,
        Enrollment.class_section_id == cs_id,
        Enrollment.roll_no.is_not(None),
    )
    return {r for r in (await db.execute(stmt)).scalars() if r}


async def promotion_sources(
    db: AsyncSession, year_id: int, cs_id: int
) -> list[tuple[Enrollment, Student]]:
    stmt = (
        select(Enrollment, Student)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == year_id,
            Enrollment.class_section_id == cs_id,
            Enrollment.status.in_(
                [EnrollmentStatus.ACTIVE, EnrollmentStatus.PROMOTED, EnrollmentStatus.LEFT]
            ),
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
        .order_by(Enrollment.roll_no, Student.first_name, Student.id)
    )
    return [(row[0], row[1]) for row in (await db.execute(stmt)).all()]


# --- Documents / timeline --------------------------------------------------------------------


async def documents(db: AsyncSession, student_id: int) -> list[StudentDocument]:
    stmt = (
        select(StudentDocument)
        .where(StudentDocument.student_id == student_id, StudentDocument.deleted_at.is_(None))
        .order_by(StudentDocument.created_at.desc(), StudentDocument.id.desc())
    )
    return list((await db.execute(stmt)).scalars())


async def timeline(db: AsyncSession, student_id: int) -> list[StudentTimelineEntry]:
    stmt = (
        select(StudentTimelineEntry)
        .where(
            StudentTimelineEntry.student_id == student_id,
            StudentTimelineEntry.deleted_at.is_(None),
        )
        .order_by(StudentTimelineEntry.entry_date.desc(), StudentTimelineEntry.id.desc())
    )
    return list((await db.execute(stmt)).scalars())


# --- Settings --------------------------------------------------------------------------------


async def settings_row(db: AsyncSession, *, for_update: bool = False) -> StudentModuleSettings:
    stmt = select(StudentModuleSettings).limit(1)
    if for_update:
        stmt = stmt.with_for_update()
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        # Concurrency-safe creation of the singleton row.
        await db.execute(
            pg_insert(StudentModuleSettings).values(singleton=True).on_conflict_do_nothing()
        )
        row = (await db.execute(stmt)).scalar_one()
    return row
