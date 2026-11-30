"""Read-only lookups of the shared student/staff models used for printing.

Students are read with their enrollment for the requested academic year (class/section,
roll number) and their primary guardian; staff with department and designation. Only the
fields listed in the placeholder/ID-card registries are ever copied into a print context.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.certificates.rendering import format_date
from app.modules.certificates.schemas import CertificateStudentOption, IdCardStaffOption
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, Guardian, Student, StudentGuardian

MAX_BATCH = 200


@dataclass(slots=True)
class StudentInfo:
    student: Student
    enrollment: Enrollment | None
    guardian: Guardian | None

    @property
    def class_name(self) -> str:
        return self.enrollment.class_section.school_class.name if self.enrollment else ""

    @property
    def section_name(self) -> str:
        return self.enrollment.class_section.section.name if self.enrollment else ""

    @property
    def class_section(self) -> str:
        return self.enrollment.class_section.label if self.enrollment else ""


def _label(value: Any) -> str:
    if value is None:
        return ""
    raw = getattr(value, "value", value)
    return str(raw).replace("_", " ").capitalize() if hasattr(value, "value") else str(raw)


def unique_ids(ids: Iterable[int], field: str) -> list[int]:
    seen = list(dict.fromkeys(ids))
    if not seen:
        raise ValidationFailed("Select at least one person", details={"field": field})
    if len(seen) > MAX_BATCH:
        raise ValidationFailed(
            f"At most {MAX_BATCH} people can be printed at once", details={"field": field}
        )
    return seen


async def load_students(
    db: AsyncSession, ids: Iterable[int], year_id: int | None, *, field: str = "student_ids"
) -> list[StudentInfo]:
    """Students in the given order; unknown or deleted ids raise ``ValidationFailed``."""
    wanted = list(ids)
    rows = (
        (
            await db.execute(
                select(Student).where(Student.id.in_(wanted), Student.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    )
    by_id = {s.id: s for s in rows}
    missing = [i for i in wanted if i not in by_id]
    if missing:
        raise ValidationFailed("Unknown students", details={"field": field, "ids": missing})
    enrollments: dict[int, Enrollment] = {}
    if year_id is not None:
        result = await db.execute(
            select(Enrollment).where(
                Enrollment.student_id.in_(wanted), Enrollment.academic_year_id == year_id
            )
        )
        enrollments = {e.student_id: e for e in result.scalars().all()}
    guardians: dict[int, Guardian] = {}
    links = await db.execute(
        select(StudentGuardian.student_id, Guardian)
        .join(Guardian, Guardian.id == StudentGuardian.guardian_id)
        .where(StudentGuardian.student_id.in_(wanted), Guardian.deleted_at.is_(None))
        .order_by(StudentGuardian.is_primary.desc(), StudentGuardian.id)
    )
    for student_id, guardian in links.all():
        guardians.setdefault(student_id, guardian)
    return [StudentInfo(by_id[i], enrollments.get(i), guardians.get(i)) for i in wanted]


async def load_student(db: AsyncSession, student_id: int, year_id: int | None) -> StudentInfo:
    student = await db.get(Student, student_id)
    if student is None or student.deleted_at is not None:
        raise NotFound("Student not found")
    return (await load_students(db, [student_id], year_id))[0]


def student_values(info: StudentInfo, date_fmt: str) -> dict[str, str]:
    """Flat placeholder values (``student.*``) for one student."""
    s, g = info.student, info.guardian
    return {
        "student.full_name": s.full_name,
        "student.first_name": s.first_name,
        "student.last_name": s.last_name or "",
        "student.admission_no": s.admission_no,
        "student.roll_no": (info.enrollment.roll_no if info.enrollment else None) or "",
        "student.class_name": info.class_name,
        "student.section_name": info.section_name,
        "student.class_section": info.class_section,
        "student.date_of_birth": format_date(s.date_of_birth, date_fmt),
        "student.gender": _label(s.gender),
        "student.admission_date": format_date(s.admission_date, date_fmt),
        "student.blood_group": s.blood_group.value if s.blood_group else "",
        "student.religion": s.religion or "",
        "student.email": s.email or "",
        "student.phone": s.mobile_no or "",
        "student.current_address": s.current_address or "",
        "student.permanent_address": s.permanent_address or "",
        "student.father_name": (g.father_name if g else None) or "",
        "student.mother_name": (g.mother_name if g else None) or "",
        "student.guardian_name": (g.display_name if g else None) or "",
        "student.guardian_relation": (g.guardian_relation if g else None) or "",
        "student.guardian_phone": (
            (g.guardian_phone or g.father_phone or g.mother_phone) if g else None
        )
        or "",
    }


# --- Pickers -----------------------------------------------------------------------------------

STUDENT_SORT = {
    "admission_no": Student.admission_no,
    "name": Student.first_name,
    "roll_no": Enrollment.roll_no,
}


def _student_option_stmt(
    year_id: int, class_section_id: int | None, search: str | None
) -> Select[Any]:
    stmt: Select[Any] = (
        select(Student, Enrollment)
        .join(Enrollment, Enrollment.student_id == Student.id)
        .where(Enrollment.academic_year_id == year_id, Student.deleted_at.is_(None))
    )
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                Student.admission_no.ilike(pattern, escape="\\"),
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def student_options(
    db: AsyncSession, year_id: int, class_section_id: int | None, params: PageParams
) -> Page[CertificateStudentOption]:
    stmt = apply_sort(
        _student_option_stmt(year_id, class_section_id, params.search),
        params.sort,
        STUDENT_SORT,
        [Student.first_name, Student.id],
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = [
        CertificateStudentOption(
            id=student.id,
            admission_no=student.admission_no,
            full_name=student.full_name,
            roll_no=enrollment.roll_no,
            class_section_id=enrollment.class_section_id,
            class_section_label=enrollment.class_section.label,
            enrollment_status=enrollment.status,
            is_active=student.is_active,
        )
        for student, enrollment in rows
    ]
    return Page[CertificateStudentOption](
        items=items, total=total, page=params.page, size=params.size
    )


STAFF_SORT = {"employee_id": Staff.employee_id, "name": Staff.first_name}


async def staff_options(
    db: AsyncSession,
    params: PageParams,
    *,
    department_id: int | None,
    designation_id: int | None,
    include_inactive: bool,
) -> Page[IdCardStaffOption]:
    stmt = select(Staff).where(Staff.deleted_at.is_(None))
    if not include_inactive:
        stmt = stmt.where(Staff.is_active.is_(True))
    if department_id is not None:
        stmt = stmt.where(Staff.department_id == department_id)
    if designation_id is not None:
        stmt = stmt.where(Staff.designation_id == designation_id)
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                Staff.employee_id.ilike(pattern, escape="\\"),
                Staff.first_name.ilike(pattern, escape="\\"),
                Staff.last_name.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(stmt, params.sort, STAFF_SORT, [Staff.first_name, Staff.id])
    rows, total = await paginate(db, stmt, params)
    items = [
        IdCardStaffOption(
            id=s.id,
            employee_id=s.employee_id,
            full_name=s.full_name,
            department=s.department.name if s.department else None,
            designation=s.designation.name if s.designation else None,
            is_active=s.is_active,
        )
        for s in rows
    ]
    return Page[IdCardStaffOption](items=items, total=total, page=params.page, size=params.size)


async def load_staff(db: AsyncSession, ids: Iterable[int]) -> list[Staff]:
    wanted = list(ids)
    rows = (
        (await db.execute(select(Staff).where(Staff.id.in_(wanted), Staff.deleted_at.is_(None))))
        .scalars()
        .all()
    )
    by_id = {s.id: s for s in rows}
    missing = [i for i in wanted if i not in by_id]
    if missing:
        raise ValidationFailed("Unknown staff", details={"field": "staff_ids", "ids": missing})
    return [by_id[i] for i in wanted]


async def class_section_or_422(db: AsyncSession, class_section_id: int) -> ClassSection:
    cs = await db.get(ClassSection, class_section_id)
    if cs is None:
        raise ValidationFailed(
            "Unknown class-section", details={"field": "class_section_id", "id": class_section_id}
        )
    return cs
