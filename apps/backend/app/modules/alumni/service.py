"""Alumni records, profiles and the alumni report.

Rules (fixing legacy docs/23 §9 and fixes ACA-29):
- an alumnus is a (non-deleted) student whose latest enrollment (by academic-year start) is
  ``alumni`` or ``left``; the pass-out year and class come from that enrollment. Nothing is
  copied, so promotion "leave" makes a student appear here immediately;
- profile extras are upserted by staff with ``alumni:add``/``alumni:edit``; removing them
  needs ``alumni:delete`` (the student record is never touched);
- the contact used for notifications is the alumni profile's, falling back to the
  student's own email / mobile number.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from typing import Any

from fastapi import UploadFile
from sqlalchemy import Select, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import NotFound
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.storage import Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.alumni.models import AlumniProfile
from app.modules.alumni.schemas import (
    AlumniFilters,
    AlumniOption,
    AlumniProfileRead,
    AlumniProfileUpdate,
    AlumniRead,
    AlumniStatus,
)
from app.modules.certificates.rendering import save_image, signed_url
from app.modules.core_academics.models import ClassSection, SchoolClass, Section
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student

ALUMNI_STATUSES = (EnrollmentStatus.ALUMNI, EnrollmentStatus.LEFT)
REPORT_LIMIT = 5000
_PROFILE_FIELDS = (
    "current_email",
    "current_phone",
    "occupation",
    "organisation",
    "address",
    "notes",
)
SORT = {
    "name": Student.first_name,
    "admission_no": Student.admission_no,
    "pass_out_year": AcademicYear.start_date,
    "class_name": SchoolClass.name,
}


def latest_enrollments() -> Any:
    """Subquery: each student's latest enrollment id (by academic-year start date)."""
    return (
        select(Enrollment.id.label("enrollment_id"), Enrollment.student_id.label("student_id"))
        .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
        .ext(distinct_on(Enrollment.student_id))
        .order_by(Enrollment.student_id, AcademicYear.start_date.desc(), Enrollment.id.desc())
        .subquery("latest_enrollment")
    )


def alumni_stmt(
    *,
    pass_out_year_id: int | None = None,
    class_id: int | None = None,
    class_section_id: int | None = None,
    status: AlumniStatus | None = None,
    search: str | None = None,
    student_ids: Sequence[int] | None = None,
) -> Select[Any]:
    latest = latest_enrollments()
    stmt: Select[Any] = (
        select(Student, Enrollment, AcademicYear, SchoolClass, Section, AlumniProfile)
        .join(latest, latest.c.student_id == Student.id)
        .join(Enrollment, Enrollment.id == latest.c.enrollment_id)
        .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
        .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .join(SchoolClass, SchoolClass.id == ClassSection.class_id)
        .join(Section, Section.id == ClassSection.section_id)
        .outerjoin(AlumniProfile, AlumniProfile.student_id == Student.id)
        .where(Student.deleted_at.is_(None), Enrollment.status.in_(ALUMNI_STATUSES))
    )
    if pass_out_year_id is not None:
        stmt = stmt.where(Enrollment.academic_year_id == pass_out_year_id)
    if class_id is not None:
        stmt = stmt.where(ClassSection.class_id == class_id)
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if status is not None:
        stmt = stmt.where(Enrollment.status == EnrollmentStatus(status.value))
    if student_ids is not None:
        stmt = stmt.where(Student.id.in_(list(student_ids)))
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                Student.admission_no.ilike(pattern, escape="\\"),
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
                Student.email.ilike(pattern, escape="\\"),
                AlumniProfile.current_email.ilike(pattern, escape="\\"),
                AlumniProfile.occupation.ilike(pattern, escape="\\"),
                AlumniProfile.organisation.ilike(pattern, escape="\\"),
            )
        )
    return stmt


def _profile_read(profile: AlumniProfile | None) -> AlumniProfileRead | None:
    if profile is None:
        return None
    return AlumniProfileRead(
        current_email=profile.current_email,
        current_phone=profile.current_phone,
        occupation=profile.occupation,
        organisation=profile.organisation,
        address=profile.address,
        notes=profile.notes,
        photo_file_id=profile.photo_file_id,
        photo_url=signed_url(profile.photo_file_id),
        updated_at=profile.updated_at,
    )


def to_read(row: Any) -> AlumniRead:
    student, enrollment, year, school_class, section, profile = row
    email = (profile.current_email if profile else None) or student.email
    phone = (profile.current_phone if profile else None) or student.mobile_no
    return AlumniRead(
        student_id=student.id,
        admission_no=student.admission_no,
        full_name=student.full_name,
        gender=student.gender,
        status=AlumniStatus(enrollment.status.value),
        left_on=enrollment.left_on,
        pass_out_year_id=year.id,
        pass_out_year=year.name,
        class_id=school_class.id,
        class_name=school_class.name,
        section_name=section.name,
        class_section_id=enrollment.class_section_id,
        class_section_label=f"{school_class.name} - {section.name}",
        student_email=student.email,
        student_phone=student.mobile_no,
        contact_email=email,
        contact_phone=phone,
        profile=_profile_read(profile),
    )


async def list_alumni(
    db: AsyncSession,
    params: PageParams,
    *,
    pass_out_year_id: int | None,
    class_id: int | None,
    class_section_id: int | None,
    status: AlumniStatus | None,
) -> Page[AlumniRead]:
    stmt = alumni_stmt(
        pass_out_year_id=pass_out_year_id,
        class_id=class_id,
        class_section_id=class_section_id,
        status=status,
        search=params.search,
    )
    stmt = apply_sort(stmt, params.sort, SORT, [Student.first_name, Student.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[AlumniRead](
        items=[to_read(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def get_alumnus(db: AsyncSession, student_id: int) -> AlumniRead:
    row = (await db.execute(alumni_stmt(student_ids=[student_id]))).first()
    if row is None:
        raise NotFound("Alumnus not found")
    return to_read(row)


async def filters(db: AsyncSession) -> AlumniFilters:
    latest = latest_enrollments()
    base = (
        select(AcademicYear.id, AcademicYear.name, SchoolClass.id, SchoolClass.name)
        .select_from(Enrollment)
        .join(latest, latest.c.enrollment_id == Enrollment.id)
        .join(Student, Student.id == Enrollment.student_id)
        .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
        .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .join(SchoolClass, SchoolClass.id == ClassSection.class_id)
        .where(Student.deleted_at.is_(None), Enrollment.status.in_(ALUMNI_STATUSES))
        .distinct()
    )
    rows = (await db.execute(base)).all()
    years = sorted({(r[0], r[1]) for r in rows}, key=lambda y: y[1], reverse=True)
    classes = sorted({(r[2], r[3]) for r in rows}, key=lambda c: c[1])
    return AlumniFilters(
        pass_out_years=[AlumniOption(id=i, name=n) for i, n in years],
        classes=[AlumniOption(id=i, name=n) for i, n in classes],
    )


async def _profile(db: AsyncSession, student_id: int) -> AlumniProfile | None:
    return (
        await db.execute(select(AlumniProfile).where(AlumniProfile.student_id == student_id))
    ).scalar_one_or_none()


async def upsert_profile(
    db: AsyncSession, actor: CurrentUser, student_id: int, data: AlumniProfileUpdate
) -> AlumniRead:
    await get_alumnus(db, student_id)  # 404 unless the student is an alumnus
    profile = await _profile(db, student_id)
    created = profile is None
    if profile is None:
        profile = AlumniProfile(student_id=student_id)
        db.add(profile)
    before = audit.snapshot(profile, _PROFILE_FIELDS)
    changes = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(profile, key, str(value) if value is not None else None)
    profile.updated_by_id = actor.id
    await db.flush()
    await audit.record(
        db,
        actor,
        "create" if created else "update",
        "alumni_profile",
        student_id,
        audit.diff(before, audit.snapshot(profile, _PROFILE_FIELDS)),
    )
    await db.commit()
    await db.refresh(profile)
    return await get_alumnus(db, student_id)


async def delete_profile(db: AsyncSession, actor: CurrentUser, student_id: int) -> None:
    profile = await _profile(db, student_id)
    if profile is None:
        raise NotFound("Alumni profile not found")
    snapshot = audit.snapshot(profile, _PROFILE_FIELDS)
    await db.delete(profile)
    await audit.record(db, actor, "delete", "alumni_profile", student_id, snapshot)
    await db.commit()


async def set_photo(
    db: AsyncSession, storage: Storage, actor: CurrentUser, student_id: int, upload: UploadFile
) -> AlumniRead:
    await get_alumnus(db, student_id)
    stored = await save_image(db, storage, actor, upload, "alumni_photo")
    profile = await _profile(db, student_id)
    if profile is None:
        profile = AlumniProfile(student_id=student_id)
        db.add(profile)
    old = profile.photo_file_id
    profile.photo_file_id = stored.id
    profile.updated_by_id = actor.id
    await db.flush()
    await audit.record(
        db,
        actor,
        "update_photo",
        "alumni_profile",
        student_id,
        {"photo_file_id": {"from": old, "to": stored.id}},
    )
    await db.commit()
    await db.refresh(profile)
    return await get_alumnus(db, student_id)


async def remove_photo(db: AsyncSession, actor: CurrentUser, student_id: int) -> AlumniRead:
    profile = await _profile(db, student_id)
    if profile is not None and profile.photo_file_id is not None:
        old = profile.photo_file_id
        profile.photo_file_id = None
        await audit.record(
            db,
            actor,
            "remove_photo",
            "alumni_profile",
            student_id,
            {"photo_file_id": {"from": old, "to": None}},
        )
        await db.commit()
        await db.refresh(profile)
    return await get_alumnus(db, student_id)


# --- Report ----------------------------------------------------------------------------------

REPORT_COLUMNS = (
    ("admission_no", "Admission No"),
    ("full_name", "Name"),
    ("gender", "Gender"),
    ("status", "Status"),
    ("pass_out_year", "Pass-out year"),
    ("class_section_label", "Class"),
    ("left_on", "Left on"),
    ("contact_email", "Email"),
    ("contact_phone", "Phone"),
    ("occupation", "Occupation"),
    ("organisation", "Organisation"),
    ("address", "Address"),
)


def _report_value(item: AlumniRead, key: str) -> str:
    if key in ("occupation", "organisation", "address"):
        value = getattr(item.profile, key) if item.profile else None
    else:
        value = getattr(item, key)
    if value is None:
        return ""
    return str(getattr(value, "value", value))


def _csv_safe(value: str) -> str:
    """Neutralise spreadsheet formulas (CSV injection)."""
    return f"'{value}" if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


async def report_csv(
    db: AsyncSession,
    *,
    pass_out_year_id: int | None,
    class_id: int | None,
    class_section_id: int | None,
    status: AlumniStatus | None,
    search: str | None,
) -> str:
    stmt = alumni_stmt(
        pass_out_year_id=pass_out_year_id,
        class_id=class_id,
        class_section_id=class_section_id,
        status=status,
        search=search,
    ).order_by(AcademicYear.start_date.desc(), SchoolClass.name, Student.first_name, Student.id)
    rows = (await db.execute(stmt.limit(REPORT_LIMIT))).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([label for _, label in REPORT_COLUMNS])
    for row in rows:
        item = to_read(row)
        writer.writerow([_csv_safe(_report_value(item, key)) for key, _ in REPORT_COLUMNS])
    return buffer.getvalue()
