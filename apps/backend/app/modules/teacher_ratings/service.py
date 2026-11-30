"""Teacher ratings: portal rating (students/parents) and staff moderation.

Rules:
- portal: ``require_portal_user`` + ``ensure_student_access`` (404 for someone else's child)
  and the panel's ``teachers_rating`` feature (403 ``feature_disabled``);
- a student is taught by the class teachers and timetable teachers of their class-sections in
  the year (primary enrollment plus multi-class sections); rating anyone else is refused (422
  ``not_your_teacher``);
- one rating per rater, teacher and academic year (409 ``already_rated``); new ratings wait
  for moderation (``pending``) and only ``approved`` ones count in averages;
- moderation: approve / hide (``teacher_rating:edit``), delete (``teacher_rating:delete``).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import repository as academics_repo
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Guardian
from app.modules.multi_class import service as multi_class_service
from app.modules.settings import repository as settings_repo
from app.modules.settings import service as settings_service
from app.modules.students import repository as students_repo
from app.modules.teacher_ratings.models import (
    TeacherRaterType,
    TeacherRating,
    TeacherRatingStatus,
)
from app.modules.teacher_ratings.schemas import (
    TeacherRatingCreate,
    TeacherRatingMine,
    TeacherRatingPortalList,
    TeacherRatingRead,
    TeacherRatingSummary,
    TeacherRatingTeacher,
)
from app.modules.users.models import User, UserType

FEATURE = "teachers_rating"
SORTABLE = {
    "created_at": TeacherRating.created_at,
    "rating": TeacherRating.rating,
    "status": TeacherRating.status,
}


def average(ratings: Iterable[int]) -> Decimal | None:
    """Mean of the ratings, rounded half-up to 2 decimals (``None`` when there are none)."""
    values = list(ratings)
    if not values:
        return None
    return (Decimal(sum(values)) / Decimal(len(values))).quantize(Decimal("0.01"), ROUND_HALF_UP)


# --- Portal -----------------------------------------------------------------------------------


async def ensure_feature(db: AsyncSession, current: CurrentUser) -> None:
    row = await settings_repo.get(db)
    if row is None:
        return
    panel = "student" if current.user_type is UserType.STUDENT else "parent"
    if not settings_service.effective_portal(row, panel).get(FEATURE, False):
        raise PermissionDenied("This feature is disabled for the portal", code="feature_disabled")


async def teachers_of(
    db: AsyncSession, student_id: int, year: AcademicYear
) -> dict[int, TeacherRatingTeacher]:
    """Teachers of the student's class-sections in the year (staff id -> info)."""
    enrollment = await students_repo.enrollment_for(db, student_id, year.id)
    if enrollment is None:
        return {}
    section_ids = [
        enrollment.class_section_id,
        *await multi_class_service.extra_class_section_ids(db, student_id, year.id),
    ]
    class_teachers: set[int] = set()
    subjects: dict[int, list[str]] = {}
    for cs_id in section_ids:
        stmt = academics_repo.class_teachers_stmt(year.id, cs_id, None)
        class_teachers.update(row.staff_id for row in (await db.execute(stmt)).scalars())
        for entry in await academics_repo.class_timetable(db, year.id, cs_id):
            if entry.staff_id is None:
                continue
            names = subjects.setdefault(entry.staff_id, [])
            if entry.subject is not None and entry.subject.name not in names:
                names.append(entry.subject.name)
    staff = await academics_repo.get_staff_many(db, class_teachers | set(subjects))
    return {
        s.id: TeacherRatingTeacher(
            staff_id=s.id,
            full_name=s.full_name,
            designation=s.designation.name if s.designation else None,
            is_class_teacher=s.id in class_teachers,
            subjects=sorted(subjects.get(s.id, [])),
        )
        for s in sorted(staff.values(), key=lambda s: s.full_name.lower())
        if s.is_active
    }


def _mine(row: TeacherRating) -> TeacherRatingMine:
    return TeacherRatingMine(
        id=row.id,
        rating=row.rating,
        comment=row.comment,
        status=row.status,
        created_at=row.created_at,
    )


async def portal_teachers(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> TeacherRatingPortalList:
    await ensure_student_access(db, current, student_id)
    await ensure_feature(db, current)
    teachers = await teachers_of(db, student_id, year)
    if teachers:
        stmt = select(TeacherRating).where(
            TeacherRating.rater_user_id == current.id,
            TeacherRating.academic_year_id == year.id,
            TeacherRating.staff_id.in_(teachers),
        )
        for row in (await db.execute(stmt)).scalars():
            teachers[row.staff_id].my_rating = _mine(row)
    return TeacherRatingPortalList(academic_year_id=year.id, teachers=list(teachers.values()))


async def portal_rate(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    data: TeacherRatingCreate,
) -> TeacherRatingMine:
    await ensure_student_access(db, current, student_id)
    await ensure_feature(db, current)
    if data.staff_id not in await teachers_of(db, student_id, year):
        raise ValidationFailed(
            "You can only rate teachers who teach this student",
            code="not_your_teacher",
            details=[
                {"loc": ["body", "staff_id"], "msg": "Not your teacher", "type": "value_error"}
            ],
        )
    existing = await db.execute(
        select(TeacherRating.id).where(
            TeacherRating.rater_user_id == current.id,
            TeacherRating.staff_id == data.staff_id,
            TeacherRating.academic_year_id == year.id,
        )
    )
    if existing.first() is not None:
        raise Conflict("You have already rated this teacher this year", code="already_rated")
    row = TeacherRating(
        staff_id=data.staff_id,
        academic_year_id=year.id,
        rater_user_id=current.id,
        rater_type=TeacherRaterType.STUDENT
        if current.user_type is UserType.STUDENT
        else TeacherRaterType.PARENT,
        student_id=student_id,
        rating=data.rating,
        comment=data.comment or None,
        status=TeacherRatingStatus.PENDING,
    )
    db.add(row)
    await db.flush()
    await audit.record(
        db,
        current,
        "create",
        "teacher_rating",
        row.id,
        {"staff_id": data.staff_id, "rating": data.rating, "student_id": student_id},
    )
    await db.commit()
    return _mine(row)


# --- Staff moderation -------------------------------------------------------------------------


def list_stmt(
    year_id: int, staff_id: int | None, status: TeacherRatingStatus | None
) -> Select[tuple[TeacherRating]]:
    stmt = select(TeacherRating).where(TeacherRating.academic_year_id == year_id)
    if staff_id is not None:
        stmt = stmt.where(TeacherRating.staff_id == staff_id)
    if status is not None:
        stmt = stmt.where(TeacherRating.status == status)
    return stmt


async def _reads(db: AsyncSession, rows: list[TeacherRating]) -> list[TeacherRatingRead]:
    staff = await academics_repo.get_staff_many(db, {r.staff_id for r in rows})
    students = await students_repo.get_students(db, {r.student_id for r in rows})
    user_ids = {r.rater_user_id for r in rows} | {
        r.moderated_by_user_id for r in rows if r.moderated_by_user_id
    }
    users = (
        {u.id: u for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars()}
        if user_ids
        else {}
    )
    guardian_ids = {u.guardian_id for u in users.values() if u.guardian_id}
    guardians = (
        {
            g.id: g
            for g in (
                await db.execute(select(Guardian).where(Guardian.id.in_(guardian_ids)))
            ).scalars()
        }
        if guardian_ids
        else {}
    )

    def rater_name(row: TeacherRating) -> str:
        user = users.get(row.rater_user_id)
        if row.rater_type is TeacherRaterType.PARENT and user and user.guardian_id in guardians:
            return guardians[user.guardian_id].display_name
        student = students.get(row.student_id)
        if student is not None:
            return student.full_name
        return user.username if user else ""

    out = []
    for r in rows:
        student = students.get(r.student_id)
        moderator = users.get(r.moderated_by_user_id) if r.moderated_by_user_id else None
        out.append(
            TeacherRatingRead(
                id=r.id,
                staff_id=r.staff_id,
                staff_name=staff[r.staff_id].full_name if r.staff_id in staff else "",
                academic_year_id=r.academic_year_id,
                rater_type=r.rater_type,
                rater_name=rater_name(r),
                student_id=r.student_id,
                student_name=student.full_name if student else "",
                rating=r.rating,
                comment=r.comment,
                status=r.status,
                moderated_by=moderator.username if moderator else None,
                moderated_at=r.moderated_at,
                created_at=r.created_at,
            )
        )
    return out


async def list_ratings(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    staff_id: int | None,
    status: TeacherRatingStatus | None,
) -> Page[TeacherRatingRead]:
    stmt = apply_sort(
        list_stmt(year.id, staff_id, status),
        params.sort,
        SORTABLE,
        [TeacherRating.created_at.desc(), TeacherRating.id.desc()],
    )
    if params.search:
        stmt = stmt.join(Staff, Staff.id == TeacherRating.staff_id).where(
            func.concat_ws(" ", Staff.first_name, Staff.last_name).ilike(
                like_pattern(params.search), escape="\\"
            )
            | TeacherRating.comment.ilike(like_pattern(params.search), escape="\\")
        )
    rows, total = await paginate(db, stmt, params)
    return Page[TeacherRatingRead](
        items=await _reads(db, rows), total=total, page=params.page, size=params.size
    )


async def _rating_or_404(db: AsyncSession, rating_id: int) -> TeacherRating:
    row = await db.get(TeacherRating, rating_id)
    if row is None:
        raise NotFound("Rating not found")
    return row


async def moderate(
    db: AsyncSession, actor: CurrentUser, rating_id: int, status: TeacherRatingStatus
) -> TeacherRatingRead:
    row = await _rating_or_404(db, rating_id)
    before = row.status
    row.status = status
    row.moderated_by_user_id = actor.id
    row.moderated_at = utcnow()
    await audit.record(
        db,
        actor,
        "approve" if status is TeacherRatingStatus.APPROVED else "hide",
        "teacher_rating",
        row.id,
        {"status": {"from": before.value, "to": status.value}},
    )
    await db.commit()
    return (await _reads(db, [row]))[0]


async def delete_rating(db: AsyncSession, actor: CurrentUser, rating_id: int) -> None:
    row = await _rating_or_404(db, rating_id)
    await audit.record(
        db,
        actor,
        "delete",
        "teacher_rating",
        row.id,
        {"staff_id": row.staff_id, "rating": row.rating, "student_id": row.student_id},
    )
    await db.delete(row)
    await db.commit()


@dataclass
class _Bucket:
    approved: list[int] = field(default_factory=list)
    pending: int = 0
    hidden: int = 0
    distribution: dict[str, int] = field(default_factory=lambda: dict.fromkeys("12345", 0))


async def summary(
    db: AsyncSession, params: PageParams, year: AcademicYear, staff_id: int | None
) -> Page[TeacherRatingSummary]:
    """Per-teacher averages over approved ratings of the year (teachers with any rating)."""
    stmt = (
        select(TeacherRating.staff_id, TeacherRating.status, TeacherRating.rating, func.count())
        .where(TeacherRating.academic_year_id == year.id)
        .group_by(TeacherRating.staff_id, TeacherRating.status, TeacherRating.rating)
    )
    if staff_id is not None:
        stmt = stmt.where(TeacherRating.staff_id == staff_id)
    buckets: dict[int, _Bucket] = {}
    for sid, status, rating, count in (await db.execute(stmt)).all():
        bucket = buckets.setdefault(sid, _Bucket())
        if status is TeacherRatingStatus.APPROVED:
            bucket.approved.extend([rating] * int(count))
            bucket.distribution[str(rating)] += int(count)
        elif status is TeacherRatingStatus.PENDING:
            bucket.pending += int(count)
        else:
            bucket.hidden += int(count)
    staff = await academics_repo.get_staff_many(db, buckets)
    items = [
        TeacherRatingSummary(
            staff_id=sid,
            staff_name=staff[sid].full_name,
            employee_id=staff[sid].employee_id,
            approved_count=len(bucket.approved),
            average=average(bucket.approved),
            pending_count=bucket.pending,
            hidden_count=bucket.hidden,
            distribution=bucket.distribution,
        )
        for sid, bucket in buckets.items()
        if sid in staff
    ]
    items.sort(key=lambda i: (-(i.average or Decimal(0)), i.staff_name.lower()))
    start = params.offset
    return Page[TeacherRatingSummary](
        items=items[start : start + params.size],
        total=len(items),
        page=params.page,
        size=params.size,
    )
