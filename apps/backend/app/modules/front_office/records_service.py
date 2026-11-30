"""Visitor book, phone call log, postal dispatch/receive and complaints.

Legacy fixes (docs/41 §10): every action is permission-checked (adds needed only ``view``
and several visitor/download actions had no check); postal records are always filtered by
kind, so a dispatch permission can never touch a receive record; attachments are validated
uploads served only through these endpoints; replaced or removed files are deleted (legacy
complaint deletes left the file behind). All text is stored as entered and rendered escaped
by the UI (React), never as HTML.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from fastapi import UploadFile
from fastapi.responses import Response
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import Conflict, NotFound
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import Storage
from app.modules.dashboard.helpers import school_zone
from app.modules.dashboard.service import school_today
from app.modules.front_office import repository as repo
from app.modules.front_office import service as base
from app.modules.front_office.models import (
    CallType,
    ComplaintStatus,
    FrontOfficeComplaint,
    FrontOfficeComplaintType,
    FrontOfficePhoneCall,
    FrontOfficePostalRecord,
    FrontOfficeSource,
    FrontOfficeVisitor,
    FrontOfficeVisitorPurpose,
    MeetingWith,
    PostalKind,
)
from app.modules.front_office.schemas import (
    FrontOfficeCheckOut,
    FrontOfficeComplaintCreate,
    FrontOfficeComplaintRead,
    FrontOfficeComplaintUpdate,
    FrontOfficeNamedRef,
    FrontOfficePhoneCallCreate,
    FrontOfficePhoneCallRead,
    FrontOfficePhoneCallUpdate,
    FrontOfficePostalCreate,
    FrontOfficePostalRead,
    FrontOfficePostalUpdate,
    FrontOfficeStudentRef,
    FrontOfficeVisitorCreate,
    FrontOfficeVisitorRead,
    FrontOfficeVisitorUpdate,
    check_meeting,
)

REQUIRED_ON_UPDATE = frozenset(
    {
        "name", "phone", "visit_date", "number_of_persons", "meeting_with", "call_type",
        "call_date", "postal_date", "complainant_name", "complaint_date", "status",
    }
)  # fmt: skip


def _clean_changes(data: Any) -> dict[str, Any]:
    """Explicitly sent fields; ``null`` on a required field means "unchanged"."""
    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    for key in list(changes):
        if changes[key] is None and key in REQUIRED_ON_UPDATE:
            changes.pop(key)
    if changes.get("email") is not None:
        changes["email"] = str(changes["email"])
    return changes


def _ref(names: dict[int, str], item_id: int | None) -> FrontOfficeNamedRef | None:
    if item_id is None or item_id not in names:
        return None
    return FrontOfficeNamedRef(id=item_id, name=names[item_id])


async def _apply(
    db: AsyncSession, actor: CurrentUser, entity: str, row: Any, changes: dict[str, Any]
) -> None:
    before = audit.snapshot(row, changes)
    for key, value in changes.items():
        setattr(row, key, value)
    diff = audit.diff(before, audit.snapshot(row, changes))
    if diff:
        await audit.record(db, actor, "update", entity, row.id, diff)


async def _current_year_id(db: AsyncSession) -> int | None:
    settings_row = await get_school_settings_row(db)
    return settings_row.current_academic_year_id if settings_row else None


# --- Visitor book -----------------------------------------------------------------------------

VISITOR_ENTITY = "front_office_visitor"
VISITOR_SORT = {
    "visit_date": FrontOfficeVisitor.visit_date,
    "name": FrontOfficeVisitor.name,
    "check_in_time": FrontOfficeVisitor.check_in_time,
    "created_at": FrontOfficeVisitor.created_at,
}
VISITOR_AUDITED = (
    "purpose_id", "name", "phone", "email", "id_proof", "number_of_persons", "visit_date",
    "check_in_time", "check_out_time", "meeting_with", "staff_id", "student_id", "note",
)  # fmt: skip


async def _hydrate_visitors(
    db: AsyncSession, rows: list[FrontOfficeVisitor]
) -> list[FrontOfficeVisitorRead]:
    purposes = await repo.names_by_id(db, FrontOfficeVisitorPurpose, (r.purpose_id for r in rows))
    staff = await repo.staff_names(db, (r.staff_id for r in rows))
    students = await repo.students_with_section(
        db, (r.student_id for r in rows), await _current_year_id(db)
    )
    users = await repo.usernames(db, (r.created_by_user_id for r in rows))
    files = await repo.files_by_id(db, (r.id_proof_file_id for r in rows))
    result: list[FrontOfficeVisitorRead] = []
    for r in rows:
        student = students.get(r.student_id) if r.student_id else None
        result.append(
            FrontOfficeVisitorRead(
                id=r.id,
                purpose=_ref(purposes, r.purpose_id),
                name=r.name,
                phone=r.phone,
                email=r.email,
                id_proof=r.id_proof,
                id_proof_file=base.file_meta(files.get(r.id_proof_file_id or 0)),
                number_of_persons=r.number_of_persons,
                visit_date=r.visit_date,
                check_in_time=r.check_in_time,
                check_out_time=r.check_out_time,
                meeting_with=r.meeting_with,
                staff=_ref(staff, r.staff_id),
                student=(
                    FrontOfficeStudentRef(
                        id=student[0].id,
                        full_name=student[0].full_name,
                        admission_no=student[0].admission_no,
                        class_section_label=student[1],
                    )
                    if student
                    else None
                ),
                note=r.note,
                created_by=users.get(r.created_by_user_id or 0),
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return result


async def _visitor_or_404(db: AsyncSession, visitor_id: int) -> FrontOfficeVisitor:
    row = await db.get(FrontOfficeVisitor, visitor_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Visitor not found")
    return row


async def _visitor_read(db: AsyncSession, row: FrontOfficeVisitor) -> FrontOfficeVisitorRead:
    return (await _hydrate_visitors(db, [row]))[0]


def visitors_stmt(
    *,
    search: str | None,
    date_from: date | None,
    date_to: date | None,
    purpose_id: int | None,
    meeting_with: MeetingWith | None,
    staff_id: int | None,
    student_id: int | None,
    checked_out: bool | None,
) -> Select[Any]:
    v = FrontOfficeVisitor
    stmt = repo.visitor_base()
    clause = repo.search_any(search, v.name, v.phone, v.id_proof)
    if clause is not None:
        stmt = stmt.where(clause)
    stmt = stmt.where(*repo.date_range(v.visit_date, date_from, date_to))
    for column, value in (
        (v.purpose_id, purpose_id),
        (v.meeting_with, meeting_with),
        (v.staff_id, staff_id),
        (v.student_id, student_id),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    if checked_out is True:
        stmt = stmt.where(v.check_out_time.is_not(None))
    elif checked_out is False:
        stmt = stmt.where(v.check_out_time.is_(None))
    return stmt


async def list_visitors(
    db: AsyncSession, params: PageParams, **filters: Any
) -> Page[FrontOfficeVisitorRead]:
    stmt = apply_sort(
        visitors_stmt(search=params.search, **filters),
        params.sort,
        VISITOR_SORT,
        [FrontOfficeVisitor.visit_date.desc(), FrontOfficeVisitor.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[FrontOfficeVisitorRead](
        items=await _hydrate_visitors(db, rows), total=total, page=params.page, size=params.size
    )


async def read_visitor(db: AsyncSession, visitor_id: int) -> FrontOfficeVisitorRead:
    return await _visitor_read(db, await _visitor_or_404(db, visitor_id))


async def _validate_visitor(
    db: AsyncSession, values: dict[str, Any], current: FrontOfficeVisitor | None
) -> None:
    def cur(field: str) -> Any:
        return getattr(current, field) if current is not None else None

    if "purpose_id" in values:
        await base.require_lookup(
            db,
            FrontOfficeVisitorPurpose,
            values["purpose_id"],
            "purpose_id",
            current=cur("purpose_id"),
        )
    if values.get("staff_id") is not None:
        await base.require_staff(db, values["staff_id"], "staff_id", current=cur("staff_id"))
    if values.get("student_id") is not None:
        await base.require_student(
            db, values["student_id"], "student_id", current=cur("student_id")
        )


async def create_visitor(
    db: AsyncSession, actor: CurrentUser, data: FrontOfficeVisitorCreate
) -> FrontOfficeVisitorRead:
    values = data.model_dump()
    if values.get("email") is not None:
        values["email"] = str(values["email"])
    await _validate_visitor(db, values, None)
    row = FrontOfficeVisitor(**values, created_by_user_id=actor.id)
    db.add(row)
    await db.flush()
    await audit.record(
        db, actor, "create", VISITOR_ENTITY, row.id, audit.snapshot(row, VISITOR_AUDITED)
    )
    await db.commit()
    return await _visitor_read(db, row)


async def update_visitor(
    db: AsyncSession, actor: CurrentUser, visitor_id: int, data: FrontOfficeVisitorUpdate
) -> FrontOfficeVisitorRead:
    row = await _visitor_or_404(db, visitor_id)
    changes = _clean_changes(data)
    meeting = changes.get("meeting_with", row.meeting_with)
    if "meeting_with" in changes:
        # Switching the target clears the other one unless it is sent explicitly.
        changes.setdefault("staff_id", row.staff_id if meeting is MeetingWith.STAFF else None)
        changes.setdefault("student_id", row.student_id if meeting is MeetingWith.STUDENT else None)
    staff_id = changes.get("staff_id", row.staff_id)
    student_id = changes.get("student_id", row.student_id)
    try:
        check_meeting(meeting, staff_id, student_id)
    except ValueError as exc:
        raise base.field_error("meeting_with", str(exc)) from exc
    check_in = changes.get("check_in_time", row.check_in_time)
    check_out = changes.get("check_out_time", row.check_out_time)
    if check_in and check_out and check_out < check_in:
        raise base.field_error("check_out_time", "Check-out cannot be before check-in")
    await _validate_visitor(db, changes, row)
    await _apply(db, actor, VISITOR_ENTITY, row, changes)
    await db.commit()
    return await _visitor_read(db, row)


async def check_out_visitor(
    db: AsyncSession, actor: CurrentUser, visitor_id: int, data: FrontOfficeCheckOut
) -> FrontOfficeVisitorRead:
    row = await _visitor_or_404(db, visitor_id)
    if row.check_out_time is not None:
        raise Conflict("This visitor has already checked out", code="already_checked_out")
    when = data.check_out_time
    if when is None:
        now = datetime.now(await school_zone(db))
        when = time(now.hour, now.minute)
    if row.check_in_time is not None and when < row.check_in_time:
        raise base.field_error("check_out_time", "Check-out cannot be before check-in")
    await _apply(db, actor, VISITOR_ENTITY, row, {"check_out_time": when})
    await db.commit()
    return await _visitor_read(db, row)


async def delete_visitor(
    db: AsyncSession, storage: Storage, actor: CurrentUser, visitor_id: int
) -> None:
    row = await _visitor_or_404(db, visitor_id)
    file_id = row.id_proof_file_id
    row.id_proof_file_id = None
    row.soft_delete()
    await audit.record(
        db,
        actor,
        "delete",
        VISITOR_ENTITY,
        row.id,
        {"name": row.name, "visit_date": row.visit_date},
    )
    await db.commit()
    await base.discard_files(db, storage, actor, [file_id])


async def upload_id_proof(
    db: AsyncSession, storage: Storage, actor: CurrentUser, visitor_id: int, upload: UploadFile
) -> FrontOfficeVisitorRead:
    row = await _visitor_or_404(db, visitor_id)
    stored = await base.store_upload(
        db,
        storage,
        actor,
        upload,
        category="visitor_id_proof",
        extensions=base.ID_PROOF_EXTENSIONS,
    )
    old = row.id_proof_file_id
    row.id_proof_file_id = stored.id
    await audit.record(
        db,
        actor,
        "upload_id_proof",
        VISITOR_ENTITY,
        row.id,
        {"file_id": stored.id, "replaced_file_id": old},
    )
    await db.commit()
    await base.discard_files(db, storage, actor, [old])
    return await _visitor_read(db, row)


async def id_proof_file(db: AsyncSession, storage: Storage, visitor_id: int) -> Response:
    row = await _visitor_or_404(db, visitor_id)
    return await base.file_download(storage, db, row.id_proof_file_id)


async def remove_id_proof(
    db: AsyncSession, storage: Storage, actor: CurrentUser, visitor_id: int
) -> FrontOfficeVisitorRead:
    row = await _visitor_or_404(db, visitor_id)
    old = row.id_proof_file_id
    if old is None:
        raise NotFound("No ID proof attached")
    row.id_proof_file_id = None
    await audit.record(db, actor, "remove_id_proof", VISITOR_ENTITY, row.id, {"file_id": old})
    await db.commit()
    await base.discard_files(db, storage, actor, [old])
    return await _visitor_read(db, row)


# --- Phone call log ---------------------------------------------------------------------------

CALL_ENTITY = "front_office_phone_call"
CALL_SORT = {
    "call_date": FrontOfficePhoneCall.call_date,
    "name": FrontOfficePhoneCall.name,
    "follow_up_date": FrontOfficePhoneCall.follow_up_date,
    "created_at": FrontOfficePhoneCall.created_at,
}
CALL_AUDITED = (
    "call_type", "name", "phone", "call_date", "follow_up_date", "duration_minutes",
    "description", "note",
)  # fmt: skip


async def _call_reads(
    db: AsyncSession, rows: list[FrontOfficePhoneCall]
) -> list[FrontOfficePhoneCallRead]:
    users = await repo.usernames(db, (r.created_by_user_id for r in rows))
    return [
        FrontOfficePhoneCallRead.model_validate(r).model_copy(
            update={"created_by": users.get(r.created_by_user_id or 0)}
        )
        for r in rows
    ]


async def _call_or_404(db: AsyncSession, call_id: int) -> FrontOfficePhoneCall:
    row = await db.get(FrontOfficePhoneCall, call_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Phone call not found")
    return row


async def list_calls(
    db: AsyncSession,
    params: PageParams,
    *,
    call_type: CallType | None,
    date_from: date | None,
    date_to: date | None,
    follow_up_due: bool,
) -> Page[FrontOfficePhoneCallRead]:
    c = FrontOfficePhoneCall
    stmt = select(c).where(c.deleted_at.is_(None))
    clause = repo.search_any(params.search, c.name, c.phone, c.description)
    if clause is not None:
        stmt = stmt.where(clause)
    if call_type is not None:
        stmt = stmt.where(c.call_type == call_type)
    stmt = stmt.where(*repo.date_range(c.call_date, date_from, date_to))
    if follow_up_due:
        stmt = stmt.where(c.follow_up_date.is_not(None), c.follow_up_date <= await school_today(db))
    stmt = apply_sort(stmt, params.sort, CALL_SORT, [c.call_date.desc(), c.id.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[FrontOfficePhoneCallRead](
        items=await _call_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def read_call(db: AsyncSession, call_id: int) -> FrontOfficePhoneCallRead:
    return (await _call_reads(db, [await _call_or_404(db, call_id)]))[0]


async def create_call(
    db: AsyncSession, actor: CurrentUser, data: FrontOfficePhoneCallCreate
) -> FrontOfficePhoneCallRead:
    row = FrontOfficePhoneCall(**data.model_dump(), created_by_user_id=actor.id)
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", CALL_ENTITY, row.id, audit.snapshot(row, CALL_AUDITED))
    await db.commit()
    return (await _call_reads(db, [row]))[0]


async def update_call(
    db: AsyncSession, actor: CurrentUser, call_id: int, data: FrontOfficePhoneCallUpdate
) -> FrontOfficePhoneCallRead:
    row = await _call_or_404(db, call_id)
    changes = _clean_changes(data)
    call_date = changes.get("call_date", row.call_date)
    follow_up = changes.get("follow_up_date", row.follow_up_date)
    if follow_up is not None and follow_up < call_date:
        raise base.field_error("follow_up_date", "The follow-up cannot be before the call date")
    await _apply(db, actor, CALL_ENTITY, row, changes)
    await db.commit()
    return (await _call_reads(db, [row]))[0]


async def delete_call(db: AsyncSession, actor: CurrentUser, call_id: int) -> None:
    row = await _call_or_404(db, call_id)
    row.soft_delete()
    await audit.record(
        db, actor, "delete", CALL_ENTITY, row.id, {"phone": row.phone, "call_date": row.call_date}
    )
    await db.commit()


# --- Postal dispatch / receive ----------------------------------------------------------------

POSTAL_SORT = {
    "postal_date": FrontOfficePostalRecord.postal_date,
    "reference_no": FrontOfficePostalRecord.reference_no,
    "to_title": FrontOfficePostalRecord.to_title,
    "from_title": FrontOfficePostalRecord.from_title,
    "created_at": FrontOfficePostalRecord.created_at,
}
POSTAL_AUDITED = ("reference_no", "to_title", "from_title", "address", "note", "postal_date")
POSTAL_LABEL = {PostalKind.DISPATCH: "Postal dispatch", PostalKind.RECEIVE: "Postal receive"}


def postal_entity(kind: PostalKind) -> str:
    return f"front_office_postal_{kind.value}"


def _party_field(kind: PostalKind) -> str:
    return "to_title" if kind is PostalKind.DISPATCH else "from_title"


async def _postal_reads(
    db: AsyncSession, rows: list[FrontOfficePostalRecord]
) -> list[FrontOfficePostalRead]:
    users = await repo.usernames(db, (r.created_by_user_id for r in rows))
    files = await repo.files_by_id(db, (r.attachment_file_id for r in rows))
    return [
        FrontOfficePostalRead(
            id=r.id,
            kind=r.kind,
            reference_no=r.reference_no,
            to_title=r.to_title,
            from_title=r.from_title,
            address=r.address,
            note=r.note,
            postal_date=r.postal_date,
            attachment=base.file_meta(files.get(r.attachment_file_id or 0)),
            created_by=users.get(r.created_by_user_id or 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


async def _postal_or_404(
    db: AsyncSession, kind: PostalKind, record_id: int
) -> FrontOfficePostalRecord:
    row = await db.get(FrontOfficePostalRecord, record_id)
    # The kind filter matters: a dispatch id must never resolve on the receive endpoints.
    if row is None or row.deleted_at is not None or row.kind is not kind:
        raise NotFound(f"{POSTAL_LABEL[kind]} record not found")
    return row


async def list_postal(
    db: AsyncSession,
    kind: PostalKind,
    params: PageParams,
    *,
    date_from: date | None,
    date_to: date | None,
) -> Page[FrontOfficePostalRead]:
    p = FrontOfficePostalRecord
    stmt = select(p).where(p.deleted_at.is_(None), p.kind == kind)
    clause = repo.search_any(params.search, p.reference_no, p.to_title, p.from_title, p.address)
    if clause is not None:
        stmt = stmt.where(clause)
    stmt = stmt.where(*repo.date_range(p.postal_date, date_from, date_to))
    stmt = apply_sort(stmt, params.sort, POSTAL_SORT, [p.postal_date.desc(), p.id.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[FrontOfficePostalRead](
        items=await _postal_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def read_postal(db: AsyncSession, kind: PostalKind, record_id: int) -> FrontOfficePostalRead:
    return (await _postal_reads(db, [await _postal_or_404(db, kind, record_id)]))[0]


async def create_postal(
    db: AsyncSession, actor: CurrentUser, kind: PostalKind, data: FrontOfficePostalCreate
) -> FrontOfficePostalRead:
    party = _party_field(kind)
    values = data.model_dump()
    if not values.get(party):
        raise base.field_error(party, "This field is required")
    row = FrontOfficePostalRecord(**values, kind=kind, created_by_user_id=actor.id)
    db.add(row)
    await db.flush()
    await audit.record(
        db, actor, "create", postal_entity(kind), row.id, audit.snapshot(row, POSTAL_AUDITED)
    )
    await db.commit()
    return (await _postal_reads(db, [row]))[0]


async def update_postal(
    db: AsyncSession,
    actor: CurrentUser,
    kind: PostalKind,
    record_id: int,
    data: FrontOfficePostalUpdate,
) -> FrontOfficePostalRead:
    row = await _postal_or_404(db, kind, record_id)
    changes = _clean_changes(data)
    party = _party_field(kind)
    if party in changes and not changes[party]:
        raise base.field_error(party, "This field is required")
    await _apply(db, actor, postal_entity(kind), row, changes)
    await db.commit()
    return (await _postal_reads(db, [row]))[0]


async def delete_postal(
    db: AsyncSession, storage: Storage, actor: CurrentUser, kind: PostalKind, record_id: int
) -> None:
    row = await _postal_or_404(db, kind, record_id)
    file_id = row.attachment_file_id
    row.attachment_file_id = None
    row.soft_delete()
    await audit.record(
        db,
        actor,
        "delete",
        postal_entity(kind),
        row.id,
        {"reference_no": row.reference_no, "postal_date": row.postal_date},
    )
    await db.commit()
    await base.discard_files(db, storage, actor, [file_id])


async def upload_postal_attachment(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    kind: PostalKind,
    record_id: int,
    upload: UploadFile,
) -> FrontOfficePostalRead:
    row = await _postal_or_404(db, kind, record_id)
    stored = await base.store_upload(
        db,
        storage,
        actor,
        upload,
        category=f"postal_{kind.value}",
        extensions=base.ATTACHMENT_EXTENSIONS,
    )
    old = row.attachment_file_id
    row.attachment_file_id = stored.id
    await audit.record(
        db,
        actor,
        "upload_attachment",
        postal_entity(kind),
        row.id,
        {"file_id": stored.id, "replaced_file_id": old},
    )
    await db.commit()
    await base.discard_files(db, storage, actor, [old])
    return (await _postal_reads(db, [row]))[0]


async def postal_attachment(
    db: AsyncSession, storage: Storage, kind: PostalKind, record_id: int
) -> Response:
    row = await _postal_or_404(db, kind, record_id)
    return await base.file_download(storage, db, row.attachment_file_id)


async def remove_postal_attachment(
    db: AsyncSession, storage: Storage, actor: CurrentUser, kind: PostalKind, record_id: int
) -> FrontOfficePostalRead:
    row = await _postal_or_404(db, kind, record_id)
    old = row.attachment_file_id
    if old is None:
        raise NotFound("No attachment")
    row.attachment_file_id = None
    await audit.record(
        db, actor, "remove_attachment", postal_entity(kind), row.id, {"file_id": old}
    )
    await db.commit()
    await base.discard_files(db, storage, actor, [old])
    return (await _postal_reads(db, [row]))[0]


# --- Complaints -------------------------------------------------------------------------------

COMPLAINT_ENTITY = "front_office_complaint"
COMPLAINT_SORT = {
    "complaint_date": FrontOfficeComplaint.complaint_date,
    "complainant_name": FrontOfficeComplaint.complainant_name,
    "status": FrontOfficeComplaint.status,
    "resolved_on": FrontOfficeComplaint.resolved_on,
    "created_at": FrontOfficeComplaint.created_at,
}
COMPLAINT_AUDITED = (
    "complaint_type_id", "source_id", "complainant_name", "phone", "email", "complaint_date",
    "description", "assigned_staff_id", "action_taken", "note", "status", "resolved_on",
)  # fmt: skip
CLOSED_STATUSES = (ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED)


async def _complaint_reads(
    db: AsyncSession, rows: list[FrontOfficeComplaint]
) -> list[FrontOfficeComplaintRead]:
    types = await repo.names_by_id(
        db, FrontOfficeComplaintType, (r.complaint_type_id for r in rows)
    )
    sources = await repo.names_by_id(db, FrontOfficeSource, (r.source_id for r in rows))
    staff = await repo.staff_names(db, (r.assigned_staff_id for r in rows))
    users = await repo.usernames(db, (r.created_by_user_id for r in rows))
    files = await repo.files_by_id(db, (r.attachment_file_id for r in rows))
    return [
        FrontOfficeComplaintRead(
            id=r.id,
            complaint_type=_ref(types, r.complaint_type_id),
            source=_ref(sources, r.source_id),
            complainant_name=r.complainant_name,
            phone=r.phone,
            email=r.email,
            complaint_date=r.complaint_date,
            description=r.description,
            assigned_staff=_ref(staff, r.assigned_staff_id),
            action_taken=r.action_taken,
            note=r.note,
            status=r.status,
            resolved_on=r.resolved_on,
            attachment=base.file_meta(files.get(r.attachment_file_id or 0)),
            created_by=users.get(r.created_by_user_id or 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


async def _complaint_or_404(db: AsyncSession, complaint_id: int) -> FrontOfficeComplaint:
    row = await db.get(FrontOfficeComplaint, complaint_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Complaint not found")
    return row


async def _resolution(
    db: AsyncSession, status: ComplaintStatus, resolved_on: date | None, complaint_date: date
) -> date | None:
    """Resolved/closed complaints carry a resolution date (today by default); open ones none."""
    if status not in CLOSED_STATUSES:
        return None
    resolved = resolved_on or await school_today(db)
    if resolved < complaint_date:
        raise base.field_error(
            "resolved_on", "The resolution date cannot be before the complaint date"
        )
    return resolved


async def _validate_complaint(
    db: AsyncSession, values: dict[str, Any], current: FrontOfficeComplaint | None
) -> None:
    def cur(field: str) -> Any:
        return getattr(current, field) if current is not None else None

    if "complaint_type_id" in values:
        await base.require_lookup(
            db,
            FrontOfficeComplaintType,
            values["complaint_type_id"],
            "complaint_type_id",
            current=cur("complaint_type_id"),
        )
    if "source_id" in values:
        await base.require_lookup(
            db, FrontOfficeSource, values["source_id"], "source_id", current=cur("source_id")
        )
    if "assigned_staff_id" in values:
        await base.require_staff(
            db,
            values["assigned_staff_id"],
            "assigned_staff_id",
            current=cur("assigned_staff_id"),
        )


async def list_complaints(
    db: AsyncSession,
    params: PageParams,
    *,
    status: ComplaintStatus | None,
    complaint_type_id: int | None,
    source_id: int | None,
    assigned_staff_id: int | None,
    date_from: date | None,
    date_to: date | None,
) -> Page[FrontOfficeComplaintRead]:
    c = FrontOfficeComplaint
    stmt = repo.complaint_base()
    clause = repo.search_any(params.search, c.complainant_name, c.phone, c.email, c.description)
    if clause is not None:
        stmt = stmt.where(clause)
    for column, value in (
        (c.status, status),
        (c.complaint_type_id, complaint_type_id),
        (c.source_id, source_id),
        (c.assigned_staff_id, assigned_staff_id),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    stmt = stmt.where(*repo.date_range(c.complaint_date, date_from, date_to))
    stmt = apply_sort(stmt, params.sort, COMPLAINT_SORT, [c.complaint_date.desc(), c.id.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[FrontOfficeComplaintRead](
        items=await _complaint_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def read_complaint(db: AsyncSession, complaint_id: int) -> FrontOfficeComplaintRead:
    return (await _complaint_reads(db, [await _complaint_or_404(db, complaint_id)]))[0]


async def create_complaint(
    db: AsyncSession, actor: CurrentUser, data: FrontOfficeComplaintCreate
) -> FrontOfficeComplaintRead:
    values = data.model_dump()
    if values.get("email") is not None:
        values["email"] = str(values["email"])
    await _validate_complaint(db, values, None)
    values["resolved_on"] = await _resolution(
        db, data.status, data.resolved_on, data.complaint_date
    )
    row = FrontOfficeComplaint(**values, created_by_user_id=actor.id)
    db.add(row)
    await db.flush()
    await audit.record(
        db, actor, "create", COMPLAINT_ENTITY, row.id, audit.snapshot(row, COMPLAINT_AUDITED)
    )
    await db.commit()
    return (await _complaint_reads(db, [row]))[0]


async def update_complaint(
    db: AsyncSession, actor: CurrentUser, complaint_id: int, data: FrontOfficeComplaintUpdate
) -> FrontOfficeComplaintRead:
    row = await _complaint_or_404(db, complaint_id)
    changes = _clean_changes(data)
    await _validate_complaint(db, changes, row)
    status = changes.get("status", row.status)
    if {"status", "resolved_on", "complaint_date"} & changes.keys():
        resolved_on = changes.get("resolved_on", row.resolved_on)
        if "status" in changes and status in CLOSED_STATUSES and row.status not in CLOSED_STATUSES:
            resolved_on = changes.get("resolved_on")  # newly resolved: today unless given
        changes["resolved_on"] = await _resolution(
            db, status, resolved_on, changes.get("complaint_date", row.complaint_date)
        )
    await _apply(db, actor, COMPLAINT_ENTITY, row, changes)
    await db.commit()
    return (await _complaint_reads(db, [row]))[0]


async def delete_complaint(
    db: AsyncSession, storage: Storage, actor: CurrentUser, complaint_id: int
) -> None:
    row = await _complaint_or_404(db, complaint_id)
    file_id = row.attachment_file_id
    row.attachment_file_id = None
    row.soft_delete()
    await audit.record(
        db,
        actor,
        "delete",
        COMPLAINT_ENTITY,
        row.id,
        {"complainant_name": row.complainant_name, "complaint_date": row.complaint_date},
    )
    await db.commit()
    await base.discard_files(db, storage, actor, [file_id])


async def upload_complaint_attachment(
    db: AsyncSession, storage: Storage, actor: CurrentUser, complaint_id: int, upload: UploadFile
) -> FrontOfficeComplaintRead:
    row = await _complaint_or_404(db, complaint_id)
    stored = await base.store_upload(
        db,
        storage,
        actor,
        upload,
        category="complaint_attachment",
        extensions=base.ATTACHMENT_EXTENSIONS,
    )
    old = row.attachment_file_id
    row.attachment_file_id = stored.id
    await audit.record(
        db,
        actor,
        "upload_attachment",
        COMPLAINT_ENTITY,
        row.id,
        {"file_id": stored.id, "replaced_file_id": old},
    )
    await db.commit()
    await base.discard_files(db, storage, actor, [old])
    return (await _complaint_reads(db, [row]))[0]


async def complaint_attachment(db: AsyncSession, storage: Storage, complaint_id: int) -> Response:
    row = await _complaint_or_404(db, complaint_id)
    return await base.file_download(storage, db, row.attachment_file_id)


async def remove_complaint_attachment(
    db: AsyncSession, storage: Storage, actor: CurrentUser, complaint_id: int
) -> FrontOfficeComplaintRead:
    row = await _complaint_or_404(db, complaint_id)
    old = row.attachment_file_id
    if old is None:
        raise NotFound("No attachment")
    row.attachment_file_id = None
    await audit.record(db, actor, "remove_attachment", COMPLAINT_ENTITY, row.id, {"file_id": old})
    await db.commit()
    await base.discard_files(db, storage, actor, [old])
    return (await _complaint_reads(db, [row]))[0]
