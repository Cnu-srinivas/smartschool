"""Student CV: settings, CV data, PDFs and the portal view.

Rules (fixing legacy docs/23 §8 and fixes ACA-28):
- every endpoint declares ``cv_build`` / ``cv_download`` / ``cv_setting`` (legacy had none);
- the CV is plain text in validated, bounded fields; the PDF template autoescapes it;
- settings choose the printed sections and whether students may edit (``portal_edit``)
  and students/parents may download (``portal_download``) their CV in the portal;
  in the portal only the student themself may edit, a parent may only view/download;
- every write is audited (``student_cv``, entity id = student id).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import structlog
from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import NotFound, PermissionDenied, ValidationFailed
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.storage import Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.certificates import people
from app.modules.certificates.rendering import (
    format_date,
    image_data_uri,
    render_pdf_or_503,
    school_branding,
    school_date_format,
    signed_url,
)
from app.modules.core_students.models import Enrollment, Student
from app.modules.portal.service import ensure_feature
from app.modules.student_cv.models import StudentCv
from app.modules.student_cv.schemas import (
    CvData,
    CvRead,
    CvSettings,
    CvSettingsUpdate,
    CvStudentBrief,
    CvStudentListItem,
    PortalCvRead,
)
from app.modules.users.models import UserType

logger = structlog.get_logger(__name__)
SETTINGS_KEY = "student_cv"
MODULE_KEY = "student_cv"
PDF_TEMPLATE = "student_cv/cv.html"
_SECTIONS = (
    "objective",
    "education",
    "experience",
    "skills",
    "achievements",
    "languages",
    "hobbies",
    "references",
)


# --- Settings --------------------------------------------------------------------------------


async def get_settings(db: AsyncSession) -> CvSettings:
    row = await get_school_settings_row(db)
    raw: dict[str, Any] = dict((row.extra or {}).get(SETTINGS_KEY) or {}) if row else {}
    try:
        return CvSettings.model_validate(raw)
    except ValueError:  # pragma: no cover - corrupted settings fall back to defaults
        logger.warning("student_cv_settings_invalid", raw=raw)
        return CvSettings()


async def update_settings(
    db: AsyncSession, actor: CurrentUser, data: CvSettingsUpdate
) -> CvSettings:
    row = await get_school_settings_row(db)
    if row is None:
        raise ValidationFailed("School settings are not initialised")
    current = await get_settings(db)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if "sections" in changes:
        changes["sections"] = list(dict.fromkeys(changes["sections"]))
    updated = current.model_copy(update=changes)
    before, after = current.model_dump(mode="json"), updated.model_dump(mode="json")
    extra = dict(row.extra or {})
    extra[SETTINGS_KEY] = after
    row.extra = extra  # reassign so the JSONB change is detected
    await audit.record(
        db, actor, "update", "student_cv_settings", row.id, audit.diff(before, after)
    )
    await db.commit()
    return updated


# --- Reading ---------------------------------------------------------------------------------


async def _cv(db: AsyncSession, student_id: int) -> StudentCv | None:
    return (
        await db.execute(select(StudentCv).where(StudentCv.student_id == student_id))
    ).scalar_one_or_none()


def _brief(info: people.StudentInfo) -> CvStudentBrief:
    return CvStudentBrief(
        id=info.student.id,
        admission_no=info.student.admission_no,
        full_name=info.student.full_name,
        class_section_label=info.class_section or None,
        roll_no=info.enrollment.roll_no if info.enrollment else None,
        photo_url=signed_url(info.student.photo_file_id),
    )


def _read(info: people.StudentInfo, cv: StudentCv | None) -> CvRead:
    data: dict[str, Any] = {k: getattr(cv, k) for k in _SECTIONS} if cv else {}
    return CvRead.model_validate(
        {
            **CvData().model_dump(),
            **{k: v for k, v in data.items() if v is not None},
            "student": _brief(info),
            "exists": cv is not None,
            "updated_at": cv.updated_at if cv else None,
        }
    )


async def read_cv(db: AsyncSession, student_id: int, year: AcademicYear) -> CvRead:
    info = await people.load_student(db, student_id, year.id)
    return _read(info, await _cv(db, student_id))


LIST_SORT = {
    "name": Student.first_name,
    "admission_no": Student.admission_no,
    "roll_no": Enrollment.roll_no,
    "cv_updated_at": StudentCv.updated_at,
}


def _list_stmt(
    year_id: int, class_section_id: int | None, has_cv: bool | None, search: str | None
) -> Select[Any]:
    stmt: Select[Any] = (
        select(Student, Enrollment, StudentCv)
        .join(Enrollment, Enrollment.student_id == Student.id)
        .outerjoin(StudentCv, StudentCv.student_id == Student.id)
        .where(Enrollment.academic_year_id == year_id, Student.deleted_at.is_(None))
    )
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if has_cv is True:
        stmt = stmt.where(StudentCv.id.is_not(None))
    elif has_cv is False:
        stmt = stmt.where(StudentCv.id.is_(None))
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


async def list_students(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    *,
    class_section_id: int | None,
    has_cv: bool | None,
) -> Page[CvStudentListItem]:
    stmt = apply_sort(
        _list_stmt(year.id, class_section_id, has_cv, params.search),
        params.sort,
        LIST_SORT,
        [Student.first_name, Student.id],
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[CvStudentListItem](
        items=[
            CvStudentListItem(
                student_id=student.id,
                admission_no=student.admission_no,
                full_name=student.full_name,
                class_section_id=enrollment.class_section_id,
                class_section_label=enrollment.class_section.label,
                roll_no=enrollment.roll_no,
                has_cv=cv is not None,
                cv_updated_at=cv.updated_at if cv else None,
            )
            for student, enrollment, cv in rows
        ],
        total=total,
        page=params.page,
        size=params.size,
    )


# --- Writing ---------------------------------------------------------------------------------


async def save_cv(
    db: AsyncSession, actor: CurrentUser, student_id: int, year_id: int | None, data: CvData
) -> CvRead:
    info = await people.load_student(db, student_id, year_id)
    cv = await _cv(db, student_id)
    created = cv is None
    if cv is None:
        cv = StudentCv(student_id=student_id)
        db.add(cv)
    payload = data.model_dump(mode="json")
    before = {k: getattr(cv, k, None) for k in _SECTIONS} if not created else {}
    for key in _SECTIONS:
        setattr(cv, key, payload[key])
    cv.updated_by_id = actor.id
    await db.flush()
    changed = sorted(k for k in _SECTIONS if before.get(k) != payload[k])
    await audit.record(
        db,
        actor,
        "create" if created else "update",
        "student_cv",
        student_id,
        {"sections": changed, "by": actor.user_type.value},
    )
    await db.commit()
    await db.refresh(cv)
    return _read(info, cv)


async def delete_cv(db: AsyncSession, actor: CurrentUser, student_id: int) -> None:
    cv = await _cv(db, student_id)
    if cv is None:
        raise NotFound("This student has no CV")
    await db.delete(cv)
    await audit.record(db, actor, "delete", "student_cv", student_id, None)
    await db.commit()


# --- PDF -------------------------------------------------------------------------------------


async def _cv_context(
    db: AsyncSession, storage: Storage | None, info: people.StudentInfo, cv: StudentCv | None
) -> dict[str, Any]:
    settings = await get_settings(db)
    date_fmt = await school_date_format(db)
    read = _read(info, cv)
    s, g = info.student, info.guardian
    return {
        "student": {
            "full_name": s.full_name,
            "admission_no": s.admission_no,
            "class_section": info.class_section,
            "date_of_birth": format_date(s.date_of_birth, date_fmt),
            "gender": s.gender.value.capitalize() if s.gender else "",
            "email": s.email if settings.show_contact else None,
            "phone": s.mobile_no if settings.show_contact else None,
            "address": s.current_address if settings.show_contact else None,
            "guardian": (g.display_name if g else None) if settings.show_guardian else None,
            "guardian_phone": (g.guardian_phone if g else None) if settings.show_guardian else None,
            "photo": await image_data_uri(db, storage, s.photo_file_id)
            if settings.show_photo
            else None,
        },
        "sections": [section.value for section in settings.sections],
        "cv": read.model_dump(mode="json"),
    }


async def cv_pdf(
    db: AsyncSession, storage: Storage, student_ids: Sequence[int], year_id: int | None
) -> bytes:
    ids = people.unique_ids(student_ids, "student_ids")
    infos = await people.load_students(db, ids, year_id)
    rows = await db.execute(select(StudentCv).where(StudentCv.student_id.in_(ids)))
    by_student = {cv.student_id: cv for cv in rows.scalars().all()}
    context = {
        "school": await school_branding(db, storage),
        "cvs": [await _cv_context(db, storage, i, by_student.get(i.student.id)) for i in infos],
    }
    return await render_pdf_or_503(PDF_TEMPLATE, context)


# --- Portal ----------------------------------------------------------------------------------


async def _portal_guard(db: AsyncSession, current: CurrentUser, student_id: int) -> CvSettings:
    await ensure_feature(db, current, None, MODULE_KEY)
    await ensure_student_access(db, current, student_id)
    settings = await get_settings(db)
    if not (settings.portal_edit or settings.portal_download):
        raise PermissionDenied("The CV is not available in the portal", code="feature_disabled")
    return settings


def _can_edit(current: CurrentUser, settings: CvSettings) -> bool:
    return settings.portal_edit and current.user_type is UserType.STUDENT


async def portal_read(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> PortalCvRead:
    settings = await _portal_guard(db, current, student_id)
    return PortalCvRead(
        cv=await read_cv(db, student_id, year),
        sections=settings.sections,
        can_edit=_can_edit(current, settings),
        can_download=settings.portal_download,
    )


async def portal_save(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear, data: CvData
) -> PortalCvRead:
    settings = await _portal_guard(db, current, student_id)
    if not _can_edit(current, settings):
        raise PermissionDenied("You cannot edit this CV", code="cv_edit_disabled")
    cv = await save_cv(db, current, student_id, year.id, data)
    return PortalCvRead(
        cv=cv,
        sections=settings.sections,
        can_edit=True,
        can_download=settings.portal_download,
    )


async def portal_pdf(
    db: AsyncSession, storage: Storage, current: CurrentUser, student_id: int, year: AcademicYear
) -> bytes:
    settings = await _portal_guard(db, current, student_id)
    if not settings.portal_download:
        raise PermissionDenied("CV download is disabled", code="cv_download_disabled")
    return await cv_pdf(db, storage, [student_id], year.id)
