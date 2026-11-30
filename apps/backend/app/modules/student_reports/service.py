"""Student information reports (legacy Reports -> Student Information, docs/63 §2).

Rules (legacy quirks fixed):
- every report has its own permission key (legacy checked only 6 of them);
- the login credential report shows username, account status, last login and the
  must-change-password flag, never a password (legacy displayed plain-text passwords);
- filters are bound parameters (legacy concatenated POST values into SQL);
- every list is paged; ``?format=csv`` exports up to ``MAX_EXPORT`` rows (cells that start
  with ``= + - @`` are prefixed with ``'`` against spreadsheet formula injection).

Data is read through the students / academics / admissions repositories and the shared
foundation models; nothing is written.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import Select, and_, extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import repository as academics_repo
from app.modules.academics import service as academics_service
from app.modules.academics.models import ClassTeacher
from app.modules.admissions import service as admissions_service
from app.modules.admissions.models import AdmissionStatus
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import (
    Enrollment,
    EnrollmentStatus,
    Guardian,
    Student,
    StudentGuardian,
)
from app.modules.custom_fields import hooks as custom_field_hooks
from app.modules.custom_fields import service as custom_field_service
from app.modules.custom_fields.models import CustomFieldEntity
from app.modules.custom_fields.system_fields import toggle_for_body_field
from app.modules.student_reports.schemas import (
    StudentClassSubjectRow,
    StudentGenderRatioReport,
    StudentGenderRatioRow,
    StudentGuardianReportRow,
    StudentHistoryEnrollment,
    StudentHistoryRow,
    StudentLoginInfo,
    StudentLoginReportRow,
    StudentOnlineAdmissionPage,
    StudentProfilePage,
    StudentProfileRow,
    StudentReportColumn,
    StudentReportPage,
    StudentReportRow,
    StudentSiblingChild,
    StudentSiblingRow,
    StudentTeacherRatioReport,
    StudentTeacherRatioRow,
)
from app.modules.students import repository as students_repo
from app.modules.students import service as students_service
from app.modules.users.models import User, UserType

MAX_EXPORT = 5000
SORTABLE = {
    "admission_no": Student.admission_no,
    "first_name": Student.first_name,
    "last_name": Student.last_name,
    "date_of_birth": Student.date_of_birth,
    "admission_date": Student.admission_date,
    "roll_no": Enrollment.roll_no,
}
DEFAULT_ORDER = (
    Enrollment.class_section_id.nulls_last(),
    Enrollment.roll_no.nulls_last(),
    Student.first_name,
    Student.id,
)
# Printable profile: built-in fields in display order (hidden ones follow System Fields).
PROFILE_FIELDS = (
    "admission_date", "gender", "date_of_birth", "blood_group", "religion", "caste", "category",
    "house", "mobile_no", "email", "current_address", "permanent_address", "city", "state",
    "postal_code", "national_id_no", "local_id_no", "is_rte", "previous_school", "height_cm",
    "weight_kg", "bank_account_no", "bank_name", "bank_ifsc", "father_name", "father_phone",
    "mother_name", "mother_phone", "guardian_name", "guardian_relation", "guardian_phone",
    "guardian_email", "guardian_address",
)  # fmt: skip
GUARDIAN_PROFILE_FIELDS = frozenset(
    f for f in PROFILE_FIELDS if f.startswith(("father", "mother", "guardian"))
)
BODY_FIELD = {"category": "category_id", "house": "house_id"}


@dataclass(frozen=True, slots=True)
class StudentFilters:
    class_id: int | None = None
    section_id: int | None = None
    class_section_id: int | None = None
    category_id: int | None = None
    house_id: int | None = None
    gender: Gender | None = None
    status: str = "active"
    is_rte: bool | None = None
    admitted_from: date | None = None
    admitted_to: date | None = None


# --- Helpers ----------------------------------------------------------------------------------


def export_params(params: PageParams) -> PageParams:
    return PageParams(page=1, size=MAX_EXPORT, sort=params.sort, q=params.q)


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value)
    text = value.isoformat() if isinstance(value, date | datetime) else str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text


def to_csv(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_cell(v) for v in row])
    return "﻿" + buffer.getvalue()


def in_memory_page[T](items: list[T], params: PageParams) -> Page[T]:
    start = params.offset
    return Page[T](
        items=items[start : start + params.size],
        total=len(items),
        page=params.page,
        size=params.size,
    )


def _label(enrollment: Enrollment | None) -> str | None:
    return enrollment.class_section.label if enrollment else None


def _base_stmt(
    year: AcademicYear,
    search: str | None,
    f: StudentFilters,
    *,
    enrolled_only: bool = True,
) -> Select[Any]:
    """Students with their year enrollment, category/house/disable-reason names and primary
    family (the students module's list query plus report filters)."""
    stmt = students_repo.list_stmt(
        year_id=year.id,
        search=search,
        status=f.status,
        class_id=f.class_id,
        section_id=f.section_id,
        class_section_id=f.class_section_id,
        category_id=f.category_id,
        house_id=f.house_id,
        gender=f.gender,
        guardian_id=None,
    )
    if enrolled_only:
        stmt = stmt.where(Enrollment.id.is_not(None))
    if f.is_rte is not None:
        stmt = stmt.where(Student.is_rte.is_(f.is_rte))
    if f.admitted_from is not None:
        stmt = stmt.where(Student.admission_date >= f.admitted_from)
    if f.admitted_to is not None:
        stmt = stmt.where(Student.admission_date <= f.admitted_to)
    return stmt


async def _page_rows(
    db: AsyncSession, stmt: Select[Any], params: PageParams
) -> tuple[list[Any], int]:
    stmt = apply_sort(stmt, params.sort, SORTABLE, list(DEFAULT_ORDER))
    return await paginate(db, stmt, params, scalars=False)


async def _table_columns(db: AsyncSession) -> list[StudentReportColumn]:
    return [
        StudentReportColumn(key=d.key, label=d.label, field_type=d.field_type.value)
        for d in await custom_field_hooks.definitions(db, CustomFieldEntity.STUDENT)
        if d.is_active and d.visible_on_table
    ]


# --- Student report ---------------------------------------------------------------------------


async def student_report(
    db: AsyncSession, year: AcademicYear, params: PageParams, f: StudentFilters
) -> StudentReportPage:
    rows, total = await _page_rows(db, _base_stmt(year, params.search, f), params)
    columns = await _table_columns(db)
    keys = [c.key for c in columns]
    items = [
        StudentReportRow(
            student_id=s.id,
            admission_no=s.admission_no,
            full_name=s.full_name,
            admission_date=s.admission_date,
            class_section_id=e.class_section_id if e else None,
            class_section_label=_label(e),
            roll_no=e.roll_no if e else None,
            gender=s.gender.value if s.gender else None,
            date_of_birth=s.date_of_birth,
            category=category,
            house=house,
            mobile_no=s.mobile_no,
            email=s.email,
            guardian_name=g.display_name if g else None,
            guardian_phone=(g.guardian_phone or g.father_phone or g.mother_phone) if g else None,
            is_rte=s.is_rte,
            is_active=s.is_active,
            custom_fields={k: (s.custom_fields or {}).get(k) for k in keys},
        )
        for s, e, category, house, _reason, g in rows
    ]
    return StudentReportPage(
        items=items, total=total, page=params.page, size=params.size, custom_columns=columns
    )


def student_report_csv(report: StudentReportPage) -> str:
    headers = [
        "Admission No", "Name", "Class", "Roll No", "Gender", "Date of Birth", "Admission Date",
        "Category", "House", "Mobile", "Email", "Guardian", "Guardian Phone", "RTE", "Active",
        *[c.label for c in report.custom_columns],
    ]  # fmt: skip
    return to_csv(
        headers,
        (
            [
                r.admission_no,
                r.full_name,
                r.class_section_label,
                r.roll_no,
                r.gender,
                r.date_of_birth,
                r.admission_date,
                r.category,
                r.house,
                r.mobile_no,
                r.email,
                r.guardian_name,
                r.guardian_phone,
                r.is_rte,
                r.is_active,
                *[r.custom_fields.get(c.key) for c in report.custom_columns],
            ]
            for r in report.items
        ),
    )


# --- Guardian report --------------------------------------------------------------------------


async def guardian_report(
    db: AsyncSession, year: AcademicYear, params: PageParams, f: StudentFilters
) -> Page[StudentGuardianReportRow]:
    rows, total = await _page_rows(db, _base_stmt(year, params.search, f), params)
    items = [
        StudentGuardianReportRow(
            student_id=s.id,
            admission_no=s.admission_no,
            full_name=s.full_name,
            class_section_label=_label(e),
            roll_no=e.roll_no if e else None,
            mobile_no=s.mobile_no,
            guardian_id=g.id if g else None,
            guardian_is=g.guardian_is.value if g else None,
            guardian_name=g.display_name if g else None,
            guardian_relation=g.guardian_relation if g else None,
            guardian_phone=g.guardian_phone if g else None,
            guardian_email=g.guardian_email if g else None,
            guardian_occupation=g.guardian_occupation if g else None,
            father_name=g.father_name if g else None,
            father_phone=g.father_phone if g else None,
            mother_name=g.mother_name if g else None,
            mother_phone=g.mother_phone if g else None,
        )
        for s, e, _c, _h, _r, g in rows
    ]
    return Page[StudentGuardianReportRow](
        items=items, total=total, page=params.page, size=params.size
    )


def guardian_report_csv(page: Page[StudentGuardianReportRow]) -> str:
    return to_csv(
        ["Admission No", "Student", "Class", "Roll No", "Student Mobile", "Guardian Is",
         "Guardian", "Relation", "Guardian Phone", "Guardian Email", "Occupation", "Father",
         "Father Phone", "Mother", "Mother Phone"],
        ([r.admission_no, r.full_name, r.class_section_label, r.roll_no, r.mobile_no,
          r.guardian_is, r.guardian_name, r.guardian_relation, r.guardian_phone, r.guardian_email,
          r.guardian_occupation, r.father_name, r.father_phone, r.mother_name, r.mother_phone]
         for r in page.items),
    )  # fmt: skip


# --- Student history --------------------------------------------------------------------------


async def student_history(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    f: StudentFilters,
    admission_year: int | None,
) -> Page[StudentHistoryRow]:
    filtered = f.class_id or f.section_id or f.class_section_id
    stmt = _base_stmt(year, params.search, f, enrolled_only=bool(filtered))
    if admission_year is not None:
        stmt = stmt.where(extract("year", Student.admission_date) == admission_year)
    rows, total = await _page_rows(db, stmt, params)
    ids = [s.id for s, *_ in rows]
    history: dict[int, list[StudentHistoryEnrollment]] = {i: [] for i in ids}
    if ids:
        hist_stmt = (
            select(Enrollment, AcademicYear)
            .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
            .where(Enrollment.student_id.in_(ids))
            .order_by(AcademicYear.start_date, Enrollment.id)
        )
        for enrollment, ay in (await db.execute(hist_stmt)).all():
            history[enrollment.student_id].append(
                StudentHistoryEnrollment(
                    academic_year_id=ay.id,
                    academic_year_name=ay.name,
                    class_section_label=enrollment.class_section.label,
                    roll_no=enrollment.roll_no,
                    status=enrollment.status.value,
                    enrolled_on=enrollment.enrolled_on,
                    left_on=enrollment.left_on,
                )
            )
    items = [
        StudentHistoryRow(
            student_id=s.id,
            admission_no=s.admission_no,
            full_name=s.full_name,
            admission_date=s.admission_date,
            is_active=s.is_active,
            current_class_section_label=_label(e),
            enrollments=history[s.id],
        )
        for s, e, *_ in rows
    ]
    return Page[StudentHistoryRow](items=items, total=total, page=params.page, size=params.size)


def student_history_csv(page: Page[StudentHistoryRow]) -> str:
    return to_csv(
        ["Admission No", "Student", "Admission Date", "Current Class", "Active", "History"],
        (
            [r.admission_no, r.full_name, r.admission_date, r.current_class_section_label,
             r.is_active,
             "; ".join(f"{h.academic_year_name}: {h.class_section_label} ({h.status})"
                       for h in r.enrollments)]
            for r in page.items
        ),
    )  # fmt: skip


# --- Login credentials (never passwords) ------------------------------------------------------


def _login(user: User | None) -> StudentLoginInfo | None:
    if user is None:
        return None
    return StudentLoginInfo(
        username=user.username,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        must_change_password=user.must_change_password,
    )


async def login_report(
    db: AsyncSession, year: AcademicYear, params: PageParams, f: StudentFilters
) -> Page[StudentLoginReportRow]:
    rows, total = await _page_rows(db, _base_stmt(year, params.search, f), params)
    student_ids = [s.id for s, *_ in rows]
    guardian_ids = [g.id for *_, g in rows if g is not None]
    students: dict[int, User] = {}
    parents: dict[int, User] = {}
    if student_ids:
        stmt = select(User).where(
            User.user_type == UserType.STUDENT,
            User.student_id.in_(student_ids),
            User.deleted_at.is_(None),
        )
        students = {u.student_id: u for u in (await db.execute(stmt)).scalars() if u.student_id}
    if guardian_ids:
        stmt = select(User).where(
            User.user_type == UserType.PARENT,
            User.guardian_id.in_(guardian_ids),
            User.deleted_at.is_(None),
        )
        parents = {u.guardian_id: u for u in (await db.execute(stmt)).scalars() if u.guardian_id}
    items = [
        StudentLoginReportRow(
            student_id=s.id,
            admission_no=s.admission_no,
            full_name=s.full_name,
            class_section_label=_label(e),
            roll_no=e.roll_no if e else None,
            student_login=_login(students.get(s.id)),
            parent_login=_login(parents.get(g.id)) if g else None,
        )
        for s, e, _c, _h, _r, g in rows
    ]
    return Page[StudentLoginReportRow](items=items, total=total, page=params.page, size=params.size)


def login_report_csv(page: Page[StudentLoginReportRow]) -> str:
    def cols(info: StudentLoginInfo | None) -> list[Any]:
        if info is None:
            return ["", "", "", ""]
        return [info.username, info.is_active, info.last_login_at, info.must_change_password]

    return to_csv(
        ["Admission No", "Student", "Class", "Roll No", "Student Username", "Student Active",
         "Student Last Login", "Student Must Change Password", "Parent Username", "Parent Active",
         "Parent Last Login", "Parent Must Change Password"],
        ([r.admission_no, r.full_name, r.class_section_label, r.roll_no,
          *cols(r.student_login), *cols(r.parent_login)] for r in page.items),
    )  # fmt: skip


# --- Class subjects ---------------------------------------------------------------------------


async def _class_sections(
    db: AsyncSession, class_id: int | None, class_section_id: int | None
) -> list[ClassSection]:
    if class_section_id is not None:
        cs = await academics_repo.get_class_section(db, class_section_id)
        return [cs] if cs else []
    stmt = academics_repo.class_section_options_stmt(None, class_id, True)
    return [row[0] for row in (await db.execute(stmt)).all()]


async def class_subject_report(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    class_id: int | None,
    class_section_id: int | None,
) -> Page[StudentClassSubjectRow]:
    rows: list[StudentClassSubjectRow] = []
    for cs in await _class_sections(db, class_id, class_section_id):
        subjects = {
            s.id: s for s in await academics_service.class_timetable_subjects(db, year, cs.id)
        }
        teachers: dict[int, list[str]] = {}
        periods: dict[int, int] = {}
        for entry in await academics_repo.class_timetable(db, year.id, cs.id):
            periods[entry.subject_id] = periods.get(entry.subject_id, 0) + 1
            if entry.subject_id not in subjects and entry.subject is not None:
                subjects[entry.subject_id] = entry.subject
            if entry.staff is not None:
                names = teachers.setdefault(entry.subject_id, [])
                if entry.staff.full_name not in names:
                    names.append(entry.staff.full_name)
        for subject in sorted(subjects.values(), key=lambda s: s.name.lower()):
            rows.append(
                StudentClassSubjectRow(
                    class_section_id=cs.id,
                    class_section_label=cs.label,
                    subject_id=subject.id,
                    subject_name=subject.name,
                    subject_code=subject.code,
                    subject_type=getattr(subject.type, "value", str(subject.type)),
                    teachers=teachers.get(subject.id, []),
                    periods_per_week=periods.get(subject.id, 0),
                )
            )
    term = (params.search or "").lower()
    if term:
        rows = [
            r for r in rows
            if term in r.subject_name.lower() or any(term in t.lower() for t in r.teachers)
        ]  # fmt: skip
    return in_memory_page(rows, params)


def class_subject_csv(page: Page[StudentClassSubjectRow]) -> str:
    return to_csv(
        ["Class", "Subject", "Code", "Type", "Teachers", "Periods per Week"],
        ([r.class_section_label, r.subject_name, r.subject_code, r.subject_type, r.teachers,
          r.periods_per_week] for r in page.items),
    )  # fmt: skip


# --- Siblings ---------------------------------------------------------------------------------


async def sibling_report(
    db: AsyncSession, year: AcademicYear, params: PageParams, f: StudentFilters
) -> Page[StudentSiblingRow]:
    counts = (
        select(StudentGuardian.guardian_id.label("guardian_id"), func.count().label("n"))
        .join(Student, Student.id == StudentGuardian.student_id)
        .where(Student.deleted_at.is_(None))
        .group_by(StudentGuardian.guardian_id)
        .having(func.count() > 1)
        .subquery()
    )
    stmt = (
        select(Guardian, counts.c.n)
        .join(counts, counts.c.guardian_id == Guardian.id)
        .where(Guardian.deleted_at.is_(None))
    )
    if f.class_id or f.section_id or f.class_section_id:
        in_class = (
            select(StudentGuardian.guardian_id)
            .join(
                Enrollment,
                and_(
                    Enrollment.student_id == StudentGuardian.student_id,
                    Enrollment.academic_year_id == year.id,
                ),
            )
            .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        )
        if f.class_section_id:
            in_class = in_class.where(Enrollment.class_section_id == f.class_section_id)
        if f.class_id:
            in_class = in_class.where(ClassSection.class_id == f.class_id)
        if f.section_id:
            in_class = in_class.where(ClassSection.section_id == f.section_id)
        stmt = stmt.where(Guardian.id.in_(in_class))
    if params.search:
        term = params.search
        stmt = stmt.where(
            students_repo.ilike(Guardian.guardian_name, term)
            | students_repo.ilike(Guardian.father_name, term)
            | students_repo.ilike(Guardian.mother_name, term)
            | students_repo.ilike(Guardian.guardian_phone, term)
        )
    stmt = stmt.order_by(Guardian.guardian_name.nulls_last(), Guardian.father_name, Guardian.id)
    rows, total = await paginate(db, stmt, params, scalars=False)
    guardians = [g for g, _ in rows]
    children = await students_repo.guardian_children(db, [g.id for g in guardians])
    enrollments = await students_repo.enrollments_for_year(
        db, year.id, [c.id for kids in children.values() for c in kids]
    )
    items = [
        StudentSiblingRow(
            guardian_id=g.id,
            guardian_name=g.display_name,
            guardian_phone=g.guardian_phone or g.father_phone or g.mother_phone,
            father_name=g.father_name,
            mother_name=g.mother_name,
            child_count=int(n),
            children=[
                StudentSiblingChild(
                    student_id=c.id,
                    admission_no=c.admission_no,
                    full_name=c.full_name,
                    class_section_label=_label(enrollments.get(c.id)),
                    is_active=c.is_active,
                )
                for c in children[g.id]
            ],
        )
        for g, n in rows
    ]
    return Page[StudentSiblingRow](items=items, total=total, page=params.page, size=params.size)


def sibling_csv(page: Page[StudentSiblingRow]) -> str:
    return to_csv(
        ["Guardian", "Phone", "Father", "Mother", "Children", "Students"],
        ([r.guardian_name, r.guardian_phone, r.father_name, r.mother_name, r.child_count,
          "; ".join(f"{c.full_name} ({c.admission_no}, {c.class_section_label or '-'})"
                    for c in r.children)] for r in page.items),
    )  # fmt: skip


# --- Printable profiles -----------------------------------------------------------------------


async def visible_profile_fields(db: AsyncSession) -> list[str]:
    hidden = await custom_field_service.disabled_system_fields(db, CustomFieldEntity.STUDENT)
    out = []
    for key in PROFILE_FIELDS:
        toggle = toggle_for_body_field(CustomFieldEntity.STUDENT, BODY_FIELD.get(key, key))
        if toggle is None or toggle.key not in hidden:
            out.append(key)
    return out


async def profile_report(
    db: AsyncSession, year: AcademicYear, params: PageParams, f: StudentFilters
) -> StudentProfilePage:
    rows, total = await _page_rows(db, _base_stmt(year, params.search, f), params)
    fields = await visible_profile_fields(db)
    columns = [
        StudentReportColumn(key=d.key, label=d.label, field_type=d.field_type.value)
        for d in await custom_field_hooks.definitions(db, CustomFieldEntity.STUDENT)
        if d.is_active
    ]
    items = []
    for s, e, category, house, _reason, g in rows:
        values: dict[str, Any] = {}
        for key in fields:
            if key == "category":
                values[key] = category
            elif key == "house":
                values[key] = house
            elif key in GUARDIAN_PROFILE_FIELDS:
                values[key] = audit.snapshot(g, [key])[key] if g else None
            else:
                values[key] = audit.snapshot(s, [key])[key]
        for column in columns:
            values[f"custom:{column.key}"] = (s.custom_fields or {}).get(column.key)
        items.append(
            StudentProfileRow(
                student_id=s.id,
                admission_no=s.admission_no,
                full_name=s.full_name,
                photo_url=students_service.photo_url(s.photo_file_id),
                class_section_label=_label(e),
                roll_no=e.roll_no if e else None,
                values=values,
            )
        )
    return StudentProfilePage(
        items=items,
        total=total,
        page=params.page,
        size=params.size,
        fields=fields,
        custom_columns=columns,
    )


def profile_csv(page: StudentProfilePage) -> str:
    keys = [*page.fields, *[f"custom:{c.key}" for c in page.custom_columns]]
    headers = [*page.fields, *[c.label for c in page.custom_columns]]
    return to_csv(
        ["Admission No", "Name", "Class", "Roll No", *headers],
        ([r.admission_no, r.full_name, r.class_section_label, r.roll_no,
          *[r.values.get(k) for k in keys]] for r in page.items),
    )  # fmt: skip


# --- Ratios -----------------------------------------------------------------------------------


def _ordered(sections: dict[int, ClassSection]) -> list[ClassSection]:
    return sorted(
        sections.values(),
        key=lambda cs: (
            cs.school_class.sort_order,
            cs.school_class.name.lower(),
            cs.section.name.lower(),
        ),
    )


async def _gender_counts(db: AsyncSession, year: AcademicYear) -> dict[int, dict[str, int]]:
    stmt = (
        select(Enrollment.class_section_id, Student.gender, func.count())
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == year.id,
            Enrollment.status == EnrollmentStatus.ACTIVE,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
        .group_by(Enrollment.class_section_id, Student.gender)
    )
    out: dict[int, dict[str, int]] = {}
    for cs_id, gender, count in (await db.execute(stmt)).all():
        key = gender.value if gender is not None else "unspecified"
        out.setdefault(cs_id, {})[key] = int(count)
    return out


def _boys_to_girls(male: int, female: int) -> str | None:
    if male == 0:
        return None
    value = (Decimal(female) / Decimal(male)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return f"1:{value}"


def _gender_row(cs_id: int, label: str, counts: dict[str, int]) -> StudentGenderRatioRow:
    male, female = counts.get("male", 0), counts.get("female", 0)
    other, unspecified = counts.get("other", 0), counts.get("unspecified", 0)
    return StudentGenderRatioRow(
        class_section_id=cs_id,
        class_section_label=label,
        male=male,
        female=female,
        other=other,
        unspecified=unspecified,
        total=male + female + other + unspecified,
        boys_to_girls=_boys_to_girls(male, female),
    )


async def gender_ratio_report(db: AsyncSession, year: AcademicYear) -> StudentGenderRatioReport:
    counts = await _gender_counts(db, year)
    sections = await academics_repo.get_class_sections(db, counts)
    rows = [_gender_row(cs.id, cs.label, counts[cs.id]) for cs in _ordered(sections)]
    totals: dict[str, int] = {}
    for per_cs in counts.values():
        for key, value in per_cs.items():
            totals[key] = totals.get(key, 0) + value
    return StudentGenderRatioReport(
        academic_year_id=year.id, rows=rows, totals=_gender_row(0, "Total", totals)
    )


def gender_ratio_csv(report: StudentGenderRatioReport) -> str:
    return to_csv(
        ["Class", "Male", "Female", "Other", "Unspecified", "Total", "Boys:Girls"],
        ([r.class_section_label, r.male, r.female, r.other, r.unspecified, r.total,
          r.boys_to_girls] for r in [*report.rows, report.totals]),
    )  # fmt: skip


def _teacher_row(cs_id: int, label: str, students: int, teachers: int) -> StudentTeacherRatioRow:
    per = (
        (Decimal(students) / Decimal(teachers)).quantize(Decimal("0.01"), ROUND_HALF_UP)
        if teachers
        else None
    )
    return StudentTeacherRatioRow(
        class_section_id=cs_id,
        class_section_label=label,
        students=students,
        teachers=teachers,
        students_per_teacher=per,
        ratio=f"{per}:1" if per is not None else None,
    )


async def teacher_ratio_report(db: AsyncSession, year: AcademicYear) -> StudentTeacherRatioReport:
    """Teachers of a class-section = its class teachers plus the staff in its timetable."""
    students = {cs: sum(c.values()) for cs, c in (await _gender_counts(db, year)).items()}
    staff: dict[int, set[int]] = {}
    for row in (
        await db.execute(academics_repo.class_teachers_stmt(year.id, None, None))
    ).scalars():
        assert isinstance(row, ClassTeacher)  # noqa: S101 - query shape
        staff.setdefault(row.class_section_id, set()).add(row.staff_id)
    sections = await academics_repo.get_class_sections(db, set(students) | set(staff))
    for cs_id in sections:
        for entry in await academics_repo.class_timetable(db, year.id, cs_id):
            if entry.staff_id is not None:
                staff.setdefault(cs_id, set()).add(entry.staff_id)
    rows = [
        _teacher_row(cs.id, cs.label, students.get(cs.id, 0), len(staff.get(cs.id, set())))
        for cs in _ordered(sections)
    ]
    all_staff = set().union(*staff.values()) if staff else set()
    return StudentTeacherRatioReport(
        academic_year_id=year.id,
        rows=rows,
        totals=_teacher_row(0, "Total", sum(students.values()), len(all_staff)),
    )


def teacher_ratio_csv(report: StudentTeacherRatioReport) -> str:
    return to_csv(
        ["Class", "Students", "Teachers", "Students per Teacher", "Ratio"],
        ([r.class_section_label, r.students, r.teachers, r.students_per_teacher, r.ratio]
         for r in [*report.rows, report.totals]),
    )  # fmt: skip


# --- Online admissions ------------------------------------------------------------------------


async def online_admission_report(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    *,
    class_section_id: int | None,
    status: AdmissionStatus | None,
    submitted_from: date | None,
    submitted_to: date | None,
) -> StudentOnlineAdmissionPage:
    page, counts = await admissions_service.report_admissions(
        db,
        params,
        academic_year_id=year.id,
        class_section_id=class_section_id,
        status=status,
        submitted_from=submitted_from,
        submitted_to=submitted_to,
    )
    return StudentOnlineAdmissionPage(
        items=page.items, total=page.total, page=page.page, size=page.size, status_counts=counts
    )


def online_admission_csv(page: StudentOnlineAdmissionPage) -> str:
    return to_csv(
        ["Reference", "Status", "Applicant", "Gender", "Date of Birth", "Class", "Guardian",
         "Guardian Phone", "Email", "Submitted", "Student ID"],
        ([r.reference_no, r.status.value, r.full_name, r.gender.value, r.date_of_birth,
          r.class_section_label, r.guardian_name, r.guardian_phone, r.email, r.submitted_at,
          r.student_id] for r in page.items),
    )  # fmt: skip
