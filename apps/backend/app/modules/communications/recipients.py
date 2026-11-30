"""Recipient model and resolution helpers over the shared people tables.

Other modules build recipients with these helpers and pass them to ``notify()``::

    recipients = await student_recipients(db, [student.id])            # student + guardians
    recipients = await student_recipients(db, ids, students=False)     # guardians only
    recipients = await staff_recipients(db, [staff.id])
    recipients = await user_recipients(db, [user.id])
    recipients = [Recipient(type=RecipientType.ADDRESS, email="x@y.z")]  # raw address

Contact data is read when the helper runs, so scheduled sends always use current details.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import and_, extract, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications.models import RecipientType
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import (
    Enrollment,
    EnrollmentStatus,
    Guardian,
    Student,
    StudentGuardian,
)
from app.modules.users.models import User, UserType


@dataclass(frozen=True, slots=True)
class Recipient:
    """One person (or raw address) to notify.

    ``context`` holds per-recipient template variables (e.g. ``student_name`` for a
    guardian). ``user_id`` enables the in-app channel.
    """

    type: RecipientType
    ref_id: int | None = None
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    user_id: int | None = None
    context: Mapping[str, Any] = field(default_factory=dict)

    @property
    def identity(self) -> tuple[str, int | str | None]:
        return (self.type.value, self.ref_id if self.ref_id is not None else self.email)


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


async def _user_ids(db: AsyncSession, column: Any, ids: Iterable[int]) -> dict[int, int]:
    wanted = list(set(ids))
    if not wanted:
        return {}
    stmt = select(column, User.id).where(
        column.in_(wanted), User.deleted_at.is_(None), User.is_active.is_(True)
    )
    return {int(row[0]): int(row[1]) for row in (await db.execute(stmt)).all()}


def _guardian_phone(g: Guardian) -> str | None:
    return _clean(g.guardian_phone) or _clean(g.father_phone) or _clean(g.mother_phone)


async def student_recipients(
    db: AsyncSession,
    student_ids: Iterable[int],
    *,
    students: bool = True,
    guardians: bool = True,
) -> list[Recipient]:
    """Students and/or their guardians (one guardian entry per linked student)."""
    ids = list(dict.fromkeys(student_ids))
    if not ids:
        return []
    rows = (
        await db.execute(select(Student).where(Student.id.in_(ids), Student.deleted_at.is_(None)))
    ).scalars()
    by_id = {s.id: s for s in rows}
    result: list[Recipient] = []
    if students:
        users = await _user_ids(db, User.student_id, by_id)
        for sid in ids:
            s = by_id.get(sid)
            if s is None:
                continue
            result.append(
                Recipient(
                    type=RecipientType.STUDENT,
                    ref_id=s.id,
                    name=s.full_name,
                    email=_clean(s.email),
                    phone=_clean(s.mobile_no),
                    user_id=users.get(s.id),
                    context={"student_name": s.full_name, "first_name": s.first_name},
                )
            )
    if guardians and by_id:
        links = (
            await db.execute(
                select(StudentGuardian.student_id, Guardian)
                .join(Guardian, Guardian.id == StudentGuardian.guardian_id)
                .where(StudentGuardian.student_id.in_(list(by_id)), Guardian.deleted_at.is_(None))
                .order_by(StudentGuardian.student_id, Guardian.id)
            )
        ).all()
        users = await _user_ids(db, User.guardian_id, (g.id for _, g in links))
        for sid, g in links:
            s = by_id[sid]
            result.append(
                Recipient(
                    type=RecipientType.GUARDIAN,
                    ref_id=g.id,
                    name=g.display_name,
                    email=_clean(g.guardian_email),
                    phone=_guardian_phone(g),
                    user_id=users.get(g.id),
                    context={"student_name": s.full_name},
                )
            )
    return result


async def guardian_recipients(db: AsyncSession, guardian_ids: Iterable[int]) -> list[Recipient]:
    ids = list(dict.fromkeys(guardian_ids))
    if not ids:
        return []
    rows = (
        await db.execute(
            select(Guardian).where(Guardian.id.in_(ids), Guardian.deleted_at.is_(None))
        )
    ).scalars()
    users = await _user_ids(db, User.guardian_id, ids)
    return [
        Recipient(
            type=RecipientType.GUARDIAN,
            ref_id=g.id,
            name=g.display_name,
            email=_clean(g.guardian_email),
            phone=_guardian_phone(g),
            user_id=users.get(g.id),
        )
        for g in rows
    ]


async def staff_recipients(db: AsyncSession, staff_ids: Iterable[int]) -> list[Recipient]:
    ids = list(dict.fromkeys(staff_ids))
    if not ids:
        return []
    rows = (
        await db.execute(select(Staff).where(Staff.id.in_(ids), Staff.deleted_at.is_(None)))
    ).scalars()
    user_rows = (
        await db.execute(
            select(User).where(
                User.staff_id.in_(ids), User.deleted_at.is_(None), User.is_active.is_(True)
            )
        )
    ).scalars()
    users = {u.staff_id: u for u in user_rows}
    result = []
    for s in rows:
        user = users.get(s.id)
        result.append(
            Recipient(
                type=RecipientType.STAFF,
                ref_id=s.id,
                name=s.full_name,
                email=_clean(s.email) or (_clean(user.email) if user else None),
                phone=_clean(s.phone),
                user_id=user.id if user else None,
                context={"first_name": s.first_name},
            )
        )
    return result


async def user_recipients(db: AsyncSession, user_ids: Iterable[int]) -> list[Recipient]:
    """Resolve login accounts to their person records (falls back to the account email)."""
    ids = list(dict.fromkeys(user_ids))
    if not ids:
        return []
    users = list(
        (
            await db.execute(
                select(User).where(
                    User.id.in_(ids), User.deleted_at.is_(None), User.is_active.is_(True)
                )
            )
        ).scalars()
    )
    staff = {
        r.ref_id: r for r in await staff_recipients(db, [u.staff_id for u in users if u.staff_id])
    }
    studs = {
        r.ref_id: r
        for r in await student_recipients(
            db, [u.student_id for u in users if u.student_id], guardians=False
        )
    }
    guards = {
        r.ref_id: r
        for r in await guardian_recipients(db, [u.guardian_id for u in users if u.guardian_id])
    }
    result: list[Recipient] = []
    for u in users:
        base: Recipient | None = None
        if u.staff_id:
            base = staff.get(u.staff_id)
        elif u.student_id:
            base = studs.get(u.student_id)
        elif u.guardian_id:
            base = guards.get(u.guardian_id)
        if base is not None:
            result.append(
                Recipient(
                    type=base.type,
                    ref_id=base.ref_id,
                    name=base.name,
                    email=base.email or _clean(u.email),
                    phone=base.phone,
                    user_id=u.id,
                    context=base.context,
                )
            )
        else:
            result.append(
                Recipient(
                    type=RecipientType.USER,
                    ref_id=u.id,
                    name=u.username,
                    email=_clean(u.email),
                    user_id=u.id,
                )
            )
    return result


async def role_recipients(db: AsyncSession, role_ids: Iterable[int]) -> list[Recipient]:
    ids = list(set(role_ids))
    if not ids:
        return []
    user_ids = (
        await db.execute(
            select(User.id).where(
                User.role_id.in_(ids),
                User.user_type == UserType.STAFF,
                User.deleted_at.is_(None),
                User.is_active.is_(True),
            )
        )
    ).scalars()
    return await user_recipients(db, list(user_ids))


async def enrolled_student_ids(
    db: AsyncSession,
    academic_year_id: int,
    class_section_ids: Sequence[int] | None = None,
) -> list[int]:
    """Active students enrolled in the year (optionally only in these class-sections)."""
    stmt = (
        select(Enrollment.student_id)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == academic_year_id,
            Enrollment.status == EnrollmentStatus.ACTIVE,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
        .order_by(Enrollment.student_id)
    )
    if class_section_ids is not None:
        stmt = stmt.where(Enrollment.class_section_id.in_(list(class_section_ids)))
    return list((await db.execute(stmt)).scalars())


async def class_section_labels(db: AsyncSession) -> list[ClassSection]:
    stmt = select(ClassSection).where(ClassSection.is_active.is_(True))
    rows = list((await db.execute(stmt)).scalars())
    return sorted(rows, key=lambda cs: (cs.school_class.sort_order, cs.label))


def _birthday_filter(column: Any, today: date) -> Any:
    same_day = and_(extract("month", column) == today.month, extract("day", column) == today.day)
    if today.month == 2 and today.day == 28 and not _is_leap(today.year):
        # Feb 29 birthdays are celebrated on Feb 28 in non-leap years.
        return or_(same_day, and_(extract("month", column) == 2, extract("day", column) == 29))
    return same_day


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


async def birthday_people(
    db: AsyncSession, today: date, academic_year_id: int | None
) -> tuple[list[int], list[int]]:
    """(student_ids, staff_ids) with a birthday today (active records only)."""
    student_stmt = select(Student.id).where(
        Student.deleted_at.is_(None),
        Student.is_active.is_(True),
        _birthday_filter(Student.date_of_birth, today),
    )
    if academic_year_id is not None:
        student_stmt = student_stmt.where(
            Student.id.in_(
                select(Enrollment.student_id).where(
                    Enrollment.academic_year_id == academic_year_id,
                    Enrollment.status == EnrollmentStatus.ACTIVE,
                )
            )
        )
    staff_stmt = select(Staff.id).where(
        Staff.deleted_at.is_(None),
        Staff.is_active.is_(True),
        _birthday_filter(Staff.date_of_birth, today),
    )
    students = list((await db.execute(student_stmt)).scalars())
    staff = list((await db.execute(staff_stmt)).scalars())
    return students, staff


def dedupe(recipients: Iterable[Recipient]) -> list[Recipient]:
    """Drop repeated people (same type and record), keeping the first occurrence."""
    seen: set[tuple[str, int | str | None]] = set()
    result = []
    for r in recipients:
        if r.identity in seen:
            continue
        seen.add(r.identity)
        result.append(r)
    return result


__all__ = [
    "Recipient",
    "RecipientType",
    "birthday_people",
    "class_section_labels",
    "dedupe",
    "enrolled_student_ids",
    "guardian_recipients",
    "role_recipients",
    "staff_recipients",
    "student_recipients",
    "user_recipients",
]
