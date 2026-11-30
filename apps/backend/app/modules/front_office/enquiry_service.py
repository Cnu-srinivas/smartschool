"""Admission enquiries: CRUD, status, follow-ups timeline, stats and conversion into an
online admission application.

Legacy fixes (docs/41 §6.1, §10): adding a follow-up moves the enquiry's next follow-up date
(legacy left it stale); status changes are validated and audited (legacy accepted any string,
unaudited, with no permission check); deleting never cascades and converted enquiries are
kept; "won" can be backed by a real admission application.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.admissions import service as admissions_service
from app.modules.core_academics.models import SchoolClass
from app.modules.dashboard.service import school_today
from app.modules.front_office import repository as repo
from app.modules.front_office import service as base
from app.modules.front_office.models import (
    EnquiryStatus,
    FrontOfficeEnquiry,
    FrontOfficeEnquiryFollowUp,
    FrontOfficeReference,
    FrontOfficeSource,
)
from app.modules.front_office.schemas import (
    FrontOfficeAdmissionLink,
    FrontOfficeEnquiryConvert,
    FrontOfficeEnquiryCreate,
    FrontOfficeEnquiryRead,
    FrontOfficeEnquiryStats,
    FrontOfficeEnquiryUpdate,
    FrontOfficeFollowUpCreate,
    FrontOfficeFollowUpRead,
    FrontOfficeNamedRef,
)

ENTITY = "front_office_enquiry"
FOLLOW_UP_ENTITY = "front_office_enquiry_follow_up"
OPEN_STATUSES = (EnquiryStatus.ACTIVE, EnquiryStatus.PASSIVE)
SORTABLE = {
    "enquiry_date": FrontOfficeEnquiry.enquiry_date,
    "name": FrontOfficeEnquiry.name,
    "next_follow_up_date": FrontOfficeEnquiry.next_follow_up_date,
    "status": FrontOfficeEnquiry.status,
    "created_at": FrontOfficeEnquiry.created_at,
}
AUDITED = (
    "name", "phone", "email", "address", "description", "note", "enquiry_date",
    "next_follow_up_date", "class_id", "source_id", "reference_id", "assigned_staff_id",
    "no_of_children", "status",
)  # fmt: skip


def is_overdue(enquiry: FrontOfficeEnquiry, today: date) -> bool:
    return (
        enquiry.status in OPEN_STATUSES
        and enquiry.next_follow_up_date is not None
        and enquiry.next_follow_up_date < today
    )


def _ref(names: dict[int, str], item_id: int | None) -> FrontOfficeNamedRef | None:
    if item_id is None or item_id not in names:
        return None
    return FrontOfficeNamedRef(id=item_id, name=names[item_id])


async def hydrate(db: AsyncSession, rows: list[FrontOfficeEnquiry]) -> list[FrontOfficeEnquiryRead]:
    today = await school_today(db)
    classes = await repo.names_by_id(db, SchoolClass, (r.class_id for r in rows))
    sources = await repo.names_by_id(db, FrontOfficeSource, (r.source_id for r in rows))
    references = await repo.names_by_id(db, FrontOfficeReference, (r.reference_id for r in rows))
    staff = await repo.staff_names(db, (r.assigned_staff_id for r in rows))
    users = await repo.usernames(db, (r.created_by_user_id for r in rows))
    stats = await repo.follow_up_stats(db, (r.id for r in rows))
    admissions = await admissions_service.application_briefs(
        db, [r.online_admission_id for r in rows if r.online_admission_id is not None]
    )
    result: list[FrontOfficeEnquiryRead] = []
    for r in rows:
        count, last = stats.get(r.id, (0, None))
        brief = admissions.get(r.online_admission_id) if r.online_admission_id else None
        result.append(
            FrontOfficeEnquiryRead(
                id=r.id,
                name=r.name,
                phone=r.phone,
                email=r.email,
                address=r.address,
                description=r.description,
                note=r.note,
                enquiry_date=r.enquiry_date,
                next_follow_up_date=r.next_follow_up_date,
                school_class=_ref(classes, r.class_id),
                source=_ref(sources, r.source_id),
                reference=_ref(references, r.reference_id),
                assigned_staff=_ref(staff, r.assigned_staff_id),
                no_of_children=r.no_of_children,
                status=r.status,
                is_overdue=is_overdue(r, today),
                follow_up_count=count,
                last_follow_up_date=last,
                created_by=users.get(r.created_by_user_id) if r.created_by_user_id else None,
                created_at=r.created_at,
                updated_at=r.updated_at,
                admission=(
                    FrontOfficeAdmissionLink(
                        id=brief.id,
                        reference_no=brief.reference_no,
                        status=brief.status,
                        student_id=brief.student_id,
                    )
                    if brief
                    else None
                ),
                converted_at=r.converted_at,
            )
        )
    return result


async def _read(db: AsyncSession, row: FrontOfficeEnquiry) -> FrontOfficeEnquiryRead:
    return (await hydrate(db, [row]))[0]


async def get_or_404(db: AsyncSession, enquiry_id: int) -> FrontOfficeEnquiry:
    row = await db.get(FrontOfficeEnquiry, enquiry_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Enquiry not found")
    return row


def list_stmt(
    *,
    search: str | None,
    status: EnquiryStatus | None,
    class_id: int | None,
    source_id: int | None,
    reference_id: int | None,
    assigned_staff_id: int | None,
    date_from: date | None,
    date_to: date | None,
    follow_up_due_on: date | None,
    phone: str | None,
) -> Select[Any]:
    e = FrontOfficeEnquiry
    stmt = select(e).where(e.deleted_at.is_(None))
    clause = repo.search_any(search, e.name, e.phone, e.email)
    if clause is not None:
        stmt = stmt.where(clause)
    filters = {
        e.status: status,
        e.class_id: class_id,
        e.source_id: source_id,
        e.reference_id: reference_id,
        e.assigned_staff_id: assigned_staff_id,
    }
    for column, value in filters.items():
        if value is not None:
            stmt = stmt.where(column == value)
    if phone:
        stmt = stmt.where(e.phone == phone.strip())
    stmt = stmt.where(*repo.date_range(e.enquiry_date, date_from, date_to))
    if follow_up_due_on is not None:
        stmt = stmt.where(
            e.status.in_(OPEN_STATUSES),
            e.next_follow_up_date.is_not(None),
            e.next_follow_up_date <= follow_up_due_on,
        )
    return stmt


async def list_enquiries(
    db: AsyncSession,
    params: PageParams,
    *,
    status: EnquiryStatus | None = None,
    class_id: int | None = None,
    source_id: int | None = None,
    reference_id: int | None = None,
    assigned_staff_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    follow_up_due: bool = False,
    phone: str | None = None,
) -> Page[FrontOfficeEnquiryRead]:
    stmt = list_stmt(
        search=params.search,
        status=status,
        class_id=class_id,
        source_id=source_id,
        reference_id=reference_id,
        assigned_staff_id=assigned_staff_id,
        date_from=date_from,
        date_to=date_to,
        follow_up_due_on=await school_today(db) if follow_up_due else None,
        phone=phone,
    )
    stmt = apply_sort(
        stmt,
        params.sort,
        SORTABLE,
        [FrontOfficeEnquiry.enquiry_date.desc(), FrontOfficeEnquiry.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[FrontOfficeEnquiryRead](
        items=await hydrate(db, rows), total=total, page=params.page, size=params.size
    )


async def read_enquiry(db: AsyncSession, enquiry_id: int) -> FrontOfficeEnquiryRead:
    return await _read(db, await get_or_404(db, enquiry_id))


async def _validate_refs(
    db: AsyncSession, values: dict[str, Any], current: FrontOfficeEnquiry | None
) -> None:
    def cur(field: str) -> Any:
        return getattr(current, field) if current is not None else None

    if "class_id" in values:
        await base.require_class(db, values["class_id"], "class_id", current=cur("class_id"))
    if "source_id" in values:
        await base.require_lookup(
            db, FrontOfficeSource, values["source_id"], "source_id", current=cur("source_id")
        )
    if "reference_id" in values:
        await base.require_lookup(
            db,
            FrontOfficeReference,
            values["reference_id"],
            "reference_id",
            current=cur("reference_id"),
        )
    if "assigned_staff_id" in values:
        await base.require_staff(
            db,
            values["assigned_staff_id"],
            "assigned_staff_id",
            current=cur("assigned_staff_id"),
        )


async def create_enquiry(
    db: AsyncSession, actor: CurrentUser, data: FrontOfficeEnquiryCreate
) -> FrontOfficeEnquiryRead:
    values = data.model_dump()
    if values.get("email") is not None:
        values["email"] = str(values["email"])
    await _validate_refs(db, values, None)
    row = FrontOfficeEnquiry(**values, status=EnquiryStatus.ACTIVE, created_by_user_id=actor.id)
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", ENTITY, row.id, audit.snapshot(row, AUDITED))
    await db.commit()
    return await _read(db, row)


async def update_enquiry(
    db: AsyncSession, actor: CurrentUser, enquiry_id: int, data: FrontOfficeEnquiryUpdate
) -> FrontOfficeEnquiryRead:
    row = await get_or_404(db, enquiry_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "phone", "enquiry_date", "no_of_children", "status"):
        if key in changes and changes[key] is None:
            changes.pop(key)  # required fields are not clearable
    if changes.get("email") is not None:
        changes["email"] = str(changes["email"])
    status_changed = "status" in changes and changes["status"] is not row.status
    if status_changed and row.online_admission_id is not None:
        raise Conflict("A converted enquiry stays 'won'", code="enquiry_converted")
    enquiry_date = changes.get("enquiry_date", row.enquiry_date)
    next_date = changes.get("next_follow_up_date", row.next_follow_up_date)
    if next_date is not None and next_date < enquiry_date:
        raise base.field_error(
            "next_follow_up_date", "The next follow-up cannot be before the enquiry date"
        )
    await _validate_refs(db, changes, row)
    before = audit.snapshot(row, changes)
    for key, value in changes.items():
        setattr(row, key, value)
    diff = audit.diff(before, audit.snapshot(row, changes))
    if diff:
        await audit.record(db, actor, "update", ENTITY, row.id, diff)
    await db.commit()
    return await _read(db, row)


async def delete_enquiry(db: AsyncSession, actor: CurrentUser, enquiry_id: int) -> None:
    row = await get_or_404(db, enquiry_id)
    if row.online_admission_id is not None:
        raise Conflict(
            "This enquiry was converted into an admission application and is kept",
            code="enquiry_converted",
        )
    row.soft_delete()
    await audit.record(db, actor, "delete", ENTITY, row.id, {"name": row.name, "phone": row.phone})
    await db.commit()


# --- Follow-ups -------------------------------------------------------------------------------


async def list_follow_ups(
    db: AsyncSession, enquiry_id: int, params: PageParams
) -> Page[FrontOfficeFollowUpRead]:
    await get_or_404(db, enquiry_id)
    f = FrontOfficeEnquiryFollowUp
    stmt = (
        select(f).where(f.enquiry_id == enquiry_id).order_by(f.follow_up_date.desc(), f.id.desc())
    )
    rows, total = await paginate(db, stmt, params)
    users = await repo.usernames(db, (r.created_by_user_id for r in rows))
    items = [
        FrontOfficeFollowUpRead.model_validate(r).model_copy(
            update={"created_by": users.get(r.created_by_user_id) if r.created_by_user_id else None}
        )
        for r in rows
    ]
    return Page[FrontOfficeFollowUpRead](
        items=items, total=total, page=params.page, size=params.size
    )


async def add_follow_up(
    db: AsyncSession, actor: CurrentUser, enquiry_id: int, data: FrontOfficeFollowUpCreate
) -> FrontOfficeEnquiryRead:
    row = await get_or_404(db, enquiry_id)
    if data.status is not None and data.status is not row.status:
        if not actor.has("admission_enquiry", "edit"):
            raise PermissionDenied(
                "Changing the status needs admission_enquiry:edit",
                details={"required": "admission_enquiry:edit"},
            )
        if row.online_admission_id is not None:
            raise Conflict("A converted enquiry stays 'won'", code="enquiry_converted")
    follow_up = FrontOfficeEnquiryFollowUp(
        enquiry_id=row.id,
        follow_up_date=data.follow_up_date,
        next_follow_up_date=data.next_follow_up_date,
        response=data.response,
        note=data.note,
        created_by_user_id=actor.id,
    )
    db.add(follow_up)
    before = audit.snapshot(row, ["status", "next_follow_up_date"])
    row.next_follow_up_date = data.next_follow_up_date
    if data.status is not None:
        row.status = data.status
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        FOLLOW_UP_ENTITY,
        follow_up.id,
        {
            "enquiry_id": row.id,
            "follow_up_date": data.follow_up_date,
            "next_follow_up_date": data.next_follow_up_date,
        },
    )
    diff = audit.diff(before, audit.snapshot(row, before))
    if diff:
        await audit.record(db, actor, "follow_up", ENTITY, row.id, diff)
    await db.commit()
    return await _read(db, row)


async def delete_follow_up(
    db: AsyncSession, actor: CurrentUser, enquiry_id: int, follow_up_id: int
) -> None:
    row = await get_or_404(db, enquiry_id)
    follow_up = await db.get(FrontOfficeEnquiryFollowUp, follow_up_id)
    if follow_up is None or follow_up.enquiry_id != row.id:
        raise NotFound("Follow-up not found")
    latest = await repo.latest_follow_up(db, row.id)
    snapshot = audit.snapshot(follow_up, ["follow_up_date", "next_follow_up_date", "response"])
    await db.delete(follow_up)
    await db.flush()
    if latest is not None and latest.id == follow_up_id:
        # The enquiry's next date followed this follow-up: fall back to the previous one.
        previous = await repo.latest_follow_up(db, row.id)
        if previous is not None and previous.next_follow_up_date is not None:
            row.next_follow_up_date = previous.next_follow_up_date
    await audit.record(
        db, actor, "delete", FOLLOW_UP_ENTITY, follow_up_id, {"enquiry_id": row.id, **snapshot}
    )
    await db.commit()


# --- Conversion -------------------------------------------------------------------------------


async def convert(
    db: AsyncSession, actor: CurrentUser, enquiry_id: int, data: FrontOfficeEnquiryConvert
) -> FrontOfficeEnquiryRead:
    """Create an online admission application from the enquiry and mark it won (one
    transaction). The application is then approved or rejected in Online Admission."""
    stmt = (
        select(FrontOfficeEnquiry)
        .where(FrontOfficeEnquiry.id == enquiry_id, FrontOfficeEnquiry.deleted_at.is_(None))
        .with_for_update()
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("Enquiry not found")
    if row.online_admission_id is not None:
        raise Conflict("This enquiry was already converted", code="already_converted")
    if row.status in (EnquiryStatus.LOST, EnquiryStatus.DEAD):
        raise Conflict(
            f"A {row.status.value} enquiry cannot be converted; reopen it first",
            code="enquiry_closed",
        )
    brief = await admissions_service.create_staff_application(
        db, actor, data, source=f"front_office_enquiry:{row.id}"
    )
    previous = row.status
    row.online_admission_id = brief.id
    row.status = EnquiryStatus.WON
    row.converted_at = utcnow()
    row.converted_by_user_id = actor.id
    row.next_follow_up_date = None
    await audit.record(
        db,
        actor,
        "convert",
        ENTITY,
        row.id,
        {
            "online_admission_id": brief.id,
            "reference_no": brief.reference_no,
            "status": {"from": previous.value, "to": EnquiryStatus.WON.value},
        },
    )
    await db.commit()
    return await _read(db, row)


# --- Stats ------------------------------------------------------------------------------------


async def stats(db: AsyncSession, date_from: date, date_to: date) -> FrontOfficeEnquiryStats:
    if date_to < date_from:
        raise base.field_error("date_to", "date_to cannot be before date_from")
    counts = await repo.enquiry_status_counts(db, date_from, date_to)
    by_status = {s.value: counts.get(s.value, 0) for s in EnquiryStatus}
    return FrontOfficeEnquiryStats(
        date_from=date_from,
        date_to=date_to,
        total=sum(by_status.values()),
        by_status=by_status,
        follow_ups_due=await repo.follow_ups_due(db, await school_today(db)),
    )
