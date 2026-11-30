"""Library members (students via enrollments, staff), card numbers and borrowing policies."""

from __future__ import annotations

from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student
from app.modules.library import repository as repo
from app.modules.library.common import (
    PersonColumns,
    effective_policy,
    today,
    type_permission,
)
from app.modules.library.models import LibraryMember, LibraryMemberType, LibraryPolicy
from app.modules.library.schemas import (
    LibraryMemberDetail,
    LibraryMemberRead,
    LibraryMemberUpdate,
    LibraryPolicyRead,
    LibraryPolicyUpdate,
    LibraryStaffCandidate,
    LibraryStaffMemberCreate,
    LibraryStudentCandidate,
    LibraryStudentMemberCreate,
)

MEMBER_SORT: dict[str, Any] = {
    "name": repo.member_sort_name(),
    "card_no": func.lower(LibraryMember.card_no),
    "joined_on": LibraryMember.joined_on,
    "created_at": LibraryMember.created_at,
}


# --- Policies ---------------------------------------------------------------------------------


async def list_policies(db: AsyncSession) -> list[LibraryPolicyRead]:
    return [await effective_policy(db, t) for t in LibraryMemberType]


async def update_policy(
    db: AsyncSession, actor: CurrentUser, member_type: LibraryMemberType, data: LibraryPolicyUpdate
) -> LibraryPolicyRead:
    row = await repo.get_policy(db, member_type)
    before = (await effective_policy(db, member_type)).model_dump(
        mode="json", exclude={"is_default"}
    )
    if row is None:
        row = LibraryPolicy(member_type=member_type, **data.model_dump())
        db.add(row)
    else:
        for key, value in data.model_dump().items():
            setattr(row, key, value)
    await db.flush()
    after = (await effective_policy(db, member_type)).model_dump(
        mode="json", exclude={"is_default"}
    )
    await audit.record(
        db, actor, "update", "library_policy", member_type.value, audit.diff(before, after)
    )
    await db.commit()
    return await effective_policy(db, member_type)


# --- Reads ------------------------------------------------------------------------------------


async def _reads(
    db: AsyncSession, rows: list[Any], academic_year_id: int | None
) -> list[LibraryMemberRead]:
    members = [row[0] for row in rows]
    stats = await repo.member_stats(db, [m.id for m in members], await today(db))
    labels = (
        await repo.class_labels(
            db, [m.student_id for m in members if m.student_id], academic_year_id
        )
        if academic_year_id
        else {}
    )
    out = []
    for row in rows:
        member: LibraryMember = row[0]
        person = PersonColumns(row[1:])
        open_count, overdue, fines = stats.get(member.id, (0, 0, 0))
        out.append(
            LibraryMemberRead(
                id=member.id,
                member_type=member.member_type,
                student_id=member.student_id,
                staff_id=member.staff_id,
                card_no=member.card_no,
                is_active=member.is_active,
                joined_on=member.joined_on,
                note=member.note,
                full_name=person.full_name,
                member_code=person.code,
                class_section=labels.get(member.student_id) if member.student_id else None,
                person_active=person.active,
                open_loans=open_count,
                overdue_loans=overdue,
                unpaid_fines=fines,
            )
        )
    return out


def check_type_access(actor: CurrentUser, member_type: LibraryMemberType, action: str) -> None:
    resource = type_permission(member_type)
    if not actor.has(resource, action):
        raise PermissionDenied(details={"required": f"{resource}:{action}"})


async def list_members(
    db: AsyncSession,
    params: PageParams,
    *,
    member_type: LibraryMemberType | None,
    is_active: bool | None,
    class_section_id: int | None,
    year: AcademicYear,
) -> Page[LibraryMemberRead]:
    stmt = repo.members_stmt(
        params.search,
        member_type=member_type,
        is_active=is_active,
        class_section_id=class_section_id,
        academic_year_id=year.id,
    )
    stmt = apply_sort(stmt, params.sort or "name", MEMBER_SORT, [LibraryMember.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[LibraryMemberRead](
        items=await _reads(db, rows, year.id), total=total, page=params.page, size=params.size
    )


async def _member_row(db: AsyncSession, member_id: int) -> Any:
    stmt = repo.members_stmt(None).where(LibraryMember.id == member_id)
    row = (await db.execute(stmt)).one_or_none()
    if row is None:
        raise NotFound("Library member not found")
    return row


async def member_read(db: AsyncSession, member_id: int, year_id: int | None) -> LibraryMemberRead:
    return (await _reads(db, [await _member_row(db, member_id)], year_id))[0]


def blocked_reason(read: LibraryMemberRead, policy: LibraryPolicyRead) -> str | None:
    if not read.is_active:
        return "membership_suspended"
    if not read.person_active:
        return "person_inactive"
    if read.open_loans >= policy.max_books:
        return "loan_limit_reached"
    return None


async def member_detail(
    db: AsyncSession, actor: CurrentUser, member_id: int, year: AcademicYear
) -> LibraryMemberDetail:
    read = await member_read(db, member_id, year.id)
    if not actor.has("book_issue_return", "view"):
        check_type_access(actor, read.member_type, "view")
    policy = await effective_policy(db, read.member_type)
    reason = blocked_reason(read, policy)
    return LibraryMemberDetail(
        **read.model_dump(), policy=policy, can_borrow=reason is None, blocked_reason=reason
    )


# --- Candidates -------------------------------------------------------------------------------


async def student_candidates(
    db: AsyncSession, params: PageParams, *, class_section_id: int | None, year: AcademicYear
) -> Page[LibraryStudentCandidate]:
    """Active students enrolled in the year (optionally one class-section), with their
    membership if any."""
    stmt = (
        select(Student, Enrollment, ClassSection, LibraryMember.id, LibraryMember.card_no)
        .join(Enrollment, Enrollment.student_id == Student.id)
        .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .outerjoin(
            LibraryMember,
            (LibraryMember.student_id == Student.id) & LibraryMember.deleted_at.is_(None),
        )
        .where(
            Enrollment.academic_year_id == year.id,
            Enrollment.status == EnrollmentStatus.ACTIVE,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
    )
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if params.search:
        term = params.search
        stmt = stmt.where(
            repo.ilike(Student.first_name, term)
            | repo.ilike(Student.last_name, term)
            | repo.ilike(Student.admission_no, term)
            | repo.ilike(func.concat_ws(" ", Student.first_name, Student.last_name), term)
        )
    sort = {
        "name": func.lower(Student.first_name),
        "admission_no": Student.admission_no,
        "roll_no": Enrollment.roll_no,
    }
    stmt = apply_sort(stmt, params.sort or "name", sort, [Student.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = [
        LibraryStudentCandidate(
            student_id=student.id,
            full_name=student.full_name,
            admission_no=student.admission_no,
            class_section_id=cs.id,
            class_section=cs.label,
            roll_no=enrollment.roll_no,
            member_id=member_id,
            card_no=card_no,
        )
        for student, enrollment, cs, member_id, card_no in rows
    ]
    return Page[LibraryStudentCandidate](
        items=items, total=total, page=params.page, size=params.size
    )


async def staff_candidates(db: AsyncSession, params: PageParams) -> Page[LibraryStaffCandidate]:
    stmt = (
        select(Staff, LibraryMember.id, LibraryMember.card_no)
        .outerjoin(
            LibraryMember,
            (LibraryMember.staff_id == Staff.id) & LibraryMember.deleted_at.is_(None),
        )
        .where(Staff.deleted_at.is_(None), Staff.is_active.is_(True))
    )
    if params.search:
        term = params.search
        stmt = stmt.where(
            repo.ilike(Staff.first_name, term)
            | repo.ilike(Staff.last_name, term)
            | repo.ilike(Staff.employee_id, term)
            | repo.ilike(func.concat_ws(" ", Staff.first_name, Staff.last_name), term)
        )
    sort = {"name": func.lower(Staff.first_name), "employee_id": Staff.employee_id}
    stmt = apply_sort(stmt, params.sort or "name", sort, [Staff.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = [
        LibraryStaffCandidate(
            staff_id=staff.id,
            full_name=staff.full_name,
            employee_id=staff.employee_id,
            department=staff.department.name if staff.department else None,
            designation=staff.designation.name if staff.designation else None,
            member_id=member_id,
            card_no=card_no,
        )
        for staff, member_id, card_no in rows
    ]
    return Page[LibraryStaffCandidate](items=items, total=total, page=params.page, size=params.size)


# --- Mutations --------------------------------------------------------------------------------


async def _check_card(db: AsyncSession, card_no: str, exclude_id: int | None = None) -> None:
    if await repo.card_taken(db, card_no, exclude_id):
        raise Conflict(
            "This card number is already used by another member",
            code="card_no_taken",
            details={"card_no": "Already used by another member"},
        )


async def _assign_card(db: AsyncSession, member: LibraryMember, prefix: str) -> None:
    base = f"{prefix}{member.id:05d}"
    candidate, n = base, 1
    while await repo.card_taken(db, candidate, member.id):
        n += 1
        candidate = f"{base}-{n}"
    member.card_no = candidate


async def _create(
    db: AsyncSession,
    actor: CurrentUser,
    member_type: LibraryMemberType,
    *,
    student_id: int | None,
    staff_id: int | None,
    card_no: str | None,
    note: str | None,
    year_id: int | None,
) -> LibraryMemberRead:
    if card_no:
        await _check_card(db, card_no)
    policy = await effective_policy(db, member_type)
    member = LibraryMember(
        member_type=member_type,
        student_id=student_id,
        staff_id=staff_id,
        card_no=card_no or f"pending-{member_type.value}-{student_id or staff_id}",
        joined_on=await today(db),
        note=note,
        is_active=True,
    )
    db.add(member)
    await db.flush()
    if not card_no:
        await _assign_card(db, member, policy.card_prefix)
        await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "library_member",
        member.id,
        {
            "member_type": member_type.value,
            "student_id": student_id,
            "staff_id": staff_id,
            "card_no": member.card_no,
        },
    )
    await db.commit()
    return await member_read(db, member.id, year_id)


async def add_student_member(
    db: AsyncSession, actor: CurrentUser, data: LibraryStudentMemberCreate, year: AcademicYear
) -> LibraryMemberRead:
    student = await db.get(Student, data.student_id)
    if student is None or student.deleted_at is not None:
        raise NotFound("Student not found")
    if not student.is_active:
        raise ValidationFailed("Disabled students cannot become members", code="person_inactive")
    if await repo.member_for_student(db, student.id):
        raise Conflict("This student is already a library member", code="already_member")
    return await _create(
        db,
        actor,
        LibraryMemberType.STUDENT,
        student_id=student.id,
        staff_id=None,
        card_no=data.card_no,
        note=data.note,
        year_id=year.id,
    )


async def add_staff_member(
    db: AsyncSession, actor: CurrentUser, data: LibraryStaffMemberCreate, year: AcademicYear
) -> LibraryMemberRead:
    staff = await db.get(Staff, data.staff_id)
    if staff is None or staff.deleted_at is not None:
        raise NotFound("Staff member not found")
    if not staff.is_active:
        raise ValidationFailed("Disabled staff cannot become members", code="person_inactive")
    if await repo.member_for_staff(db, staff.id):
        raise Conflict("This staff member is already a library member", code="already_member")
    return await _create(
        db,
        actor,
        LibraryMemberType.STAFF,
        student_id=None,
        staff_id=staff.id,
        card_no=data.card_no,
        note=data.note,
        year_id=year.id,
    )


async def get_member_or_404(db: AsyncSession, member_id: int) -> LibraryMember:
    member = await repo.get_member(db, member_id)
    if member is None:
        raise NotFound("Library member not found")
    return member


async def update_member(
    db: AsyncSession,
    actor: CurrentUser,
    member_id: int,
    data: LibraryMemberUpdate,
    year: AcademicYear,
) -> LibraryMemberRead:
    member = await get_member_or_404(db, member_id)
    # Members have no ``edit`` action: managing a membership needs the type's ``add``.
    check_type_access(actor, member.member_type, "add")
    changes = data.model_dump(exclude_unset=True)
    if "card_no" in changes:
        if not changes["card_no"]:
            raise ValidationFailed("The card number is required", details={"card_no": "Required"})
        await _check_card(db, changes["card_no"], member.id)
    if changes.get("is_active") is None:
        changes.pop("is_active", None)
    before = audit.snapshot(member, changes)
    for key, value in changes.items():
        setattr(member, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "library_member",
        member.id,
        audit.diff(before, audit.snapshot(member, changes)),
    )
    await db.commit()
    return await member_read(db, member.id, year.id)


async def surrender_member(db: AsyncSession, actor: CurrentUser, member_id: int) -> None:
    """Ends a membership (soft delete; loan and fine history is kept). Refused while books
    are out or fines are unpaid."""
    member = await repo.lock_member(db, member_id)
    if member is None:
        raise NotFound("Library member not found")
    check_type_access(actor, member.member_type, "delete")
    if await repo.open_loan_count(db, member.id):
        raise Conflict(
            "This member still has books on loan; return them first", code="member_has_loans"
        )
    if await repo.unpaid_fines_total(db, member.id) > 0:
        raise Conflict(
            "This member has unpaid fines; settle or waive them first", code="member_has_fines"
        )
    member.soft_delete()
    await audit.record(
        db, actor, "delete", "library_member", member.id, {"card_no": member.card_no}
    )
    await db.commit()


# --- Integration helpers (used by portal and other modules) -----------------------------------


async def student_member(db: AsyncSession, student_id: int) -> LibraryMember | None:
    return await repo.member_for_student(db, student_id)


async def is_student_member(db: AsyncSession, student_id: int) -> bool:
    stmt = select(
        exists().where(LibraryMember.student_id == student_id, LibraryMember.deleted_at.is_(None))
    )
    return bool((await db.execute(stmt)).scalar())
