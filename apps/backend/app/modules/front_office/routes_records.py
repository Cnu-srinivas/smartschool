"""Visitor book, phone call log, postal dispatch/receive and complaint endpoints.

No ``from __future__ import annotations`` here: the postal routes are built in a function
and FastAPI must resolve their (local) dependency annotations at runtime.
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import Response

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.front_office import records_service as service
from app.modules.front_office.models import CallType, ComplaintStatus, MeetingWith, PostalKind
from app.modules.front_office.schemas import (
    FrontOfficeCheckOut,
    FrontOfficeComplaintCreate,
    FrontOfficeComplaintRead,
    FrontOfficeComplaintUpdate,
    FrontOfficePhoneCallCreate,
    FrontOfficePhoneCallRead,
    FrontOfficePhoneCallUpdate,
    FrontOfficePostalCreate,
    FrontOfficePostalRead,
    FrontOfficePostalUpdate,
    FrontOfficeVisitorCreate,
    FrontOfficeVisitorRead,
    FrontOfficeVisitorUpdate,
)

router = APIRouter(prefix="/front-office", tags=["front-office"])
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
Upload = Annotated[UploadFile, File(description="PDF or image (validated)")]
BINARY: dict[int | str, dict[str, Any]] = {200: {"content": {"application/octet-stream": {}}}}


def _dep(resource: str, action: str) -> Any:
    return Depends(require_permission(resource, action))


# --- Visitor book -----------------------------------------------------------------------------

VisitorView = Annotated[CurrentUser, _dep("visitor_book", "view")]
VisitorAdd = Annotated[CurrentUser, _dep("visitor_book", "add")]
VisitorEdit = Annotated[CurrentUser, _dep("visitor_book", "edit")]
VisitorDelete = Annotated[CurrentUser, _dep("visitor_book", "delete")]


@router.get(
    "/visitors",
    response_model=Page[FrontOfficeVisitorRead],
    summary="Visitor book (sort: visit_date, name, check_in_time)",
)
async def list_visitors(
    db: DbSession,
    _: VisitorView,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    purpose_id: Annotated[int | None, Query(ge=1)] = None,
    meeting_with: MeetingWith | None = None,
    staff_id: Annotated[int | None, Query(ge=1)] = None,
    student_id: Annotated[int | None, Query(ge=1)] = None,
    checked_out: bool | None = None,
) -> Page[FrontOfficeVisitorRead]:
    return await service.list_visitors(
        db,
        params,
        date_from=date_from,
        date_to=date_to,
        purpose_id=purpose_id,
        meeting_with=meeting_with,
        staff_id=staff_id,
        student_id=student_id,
        checked_out=checked_out,
    )


@router.post(
    "/visitors",
    response_model=FrontOfficeVisitorRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a visitor",
)
async def create_visitor(
    db: DbSession, actor: VisitorAdd, body: FrontOfficeVisitorCreate
) -> FrontOfficeVisitorRead:
    return await service.create_visitor(db, actor, body)


@router.get("/visitors/{visitor_id}", response_model=FrontOfficeVisitorRead, summary="Visitor")
async def read_visitor(db: DbSession, _: VisitorView, visitor_id: int) -> FrontOfficeVisitorRead:
    return await service.read_visitor(db, visitor_id)


@router.patch(
    "/visitors/{visitor_id}", response_model=FrontOfficeVisitorRead, summary="Update a visitor"
)
async def update_visitor(
    db: DbSession, actor: VisitorEdit, visitor_id: int, body: FrontOfficeVisitorUpdate
) -> FrontOfficeVisitorRead:
    return await service.update_visitor(db, actor, visitor_id, body)


@router.post(
    "/visitors/{visitor_id}/check-out",
    response_model=FrontOfficeVisitorRead,
    summary="Check a visitor out (defaults to now)",
)
async def check_out_visitor(
    db: DbSession, actor: VisitorEdit, visitor_id: int, body: FrontOfficeCheckOut
) -> FrontOfficeVisitorRead:
    return await service.check_out_visitor(db, actor, visitor_id, body)


@router.delete(
    "/visitors/{visitor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a visitor (and their ID proof file)",
)
async def delete_visitor(
    db: DbSession, actor: VisitorDelete, storage: StorageDep, visitor_id: int
) -> None:
    await service.delete_visitor(db, storage, actor, visitor_id)


@router.post(
    "/visitors/{visitor_id}/id-proof",
    response_model=FrontOfficeVisitorRead,
    summary="Upload or replace the visitor's ID proof scan (PDF/image)",
)
async def upload_id_proof(
    db: DbSession, actor: VisitorEdit, storage: StorageDep, visitor_id: int, file: Upload
) -> FrontOfficeVisitorRead:
    return await service.upload_id_proof(db, storage, actor, visitor_id, file)


@router.get(
    "/visitors/{visitor_id}/id-proof",
    response_class=Response,
    responses=BINARY,
    summary="Download the visitor's ID proof (visitor_book:view only)",
)
async def download_id_proof(
    db: DbSession, _: VisitorView, storage: StorageDep, visitor_id: int
) -> Response:
    return await service.id_proof_file(db, storage, visitor_id)


@router.delete(
    "/visitors/{visitor_id}/id-proof",
    response_model=FrontOfficeVisitorRead,
    summary="Remove the visitor's ID proof",
)
async def remove_id_proof(
    db: DbSession, actor: VisitorEdit, storage: StorageDep, visitor_id: int
) -> FrontOfficeVisitorRead:
    return await service.remove_id_proof(db, storage, actor, visitor_id)


# --- Phone call log ---------------------------------------------------------------------------

CallView = Annotated[CurrentUser, _dep("phone_call_log", "view")]
CallAdd = Annotated[CurrentUser, _dep("phone_call_log", "add")]
CallEdit = Annotated[CurrentUser, _dep("phone_call_log", "edit")]
CallDelete = Annotated[CurrentUser, _dep("phone_call_log", "delete")]


@router.get(
    "/phone-calls",
    response_model=Page[FrontOfficePhoneCallRead],
    summary="Phone call log (sort: call_date, name, follow_up_date)",
)
async def list_calls(
    db: DbSession,
    _: CallView,
    params: Params,
    call_type: CallType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    follow_up_due: bool = False,
) -> Page[FrontOfficePhoneCallRead]:
    return await service.list_calls(
        db,
        params,
        call_type=call_type,
        date_from=date_from,
        date_to=date_to,
        follow_up_due=follow_up_due,
    )


@router.post(
    "/phone-calls",
    response_model=FrontOfficePhoneCallRead,
    status_code=status.HTTP_201_CREATED,
    summary="Log a phone call",
)
async def create_call(
    db: DbSession, actor: CallAdd, body: FrontOfficePhoneCallCreate
) -> FrontOfficePhoneCallRead:
    return await service.create_call(db, actor, body)


@router.get("/phone-calls/{call_id}", response_model=FrontOfficePhoneCallRead, summary="Call")
async def read_call(db: DbSession, _: CallView, call_id: int) -> FrontOfficePhoneCallRead:
    return await service.read_call(db, call_id)


@router.patch(
    "/phone-calls/{call_id}", response_model=FrontOfficePhoneCallRead, summary="Update a call"
)
async def update_call(
    db: DbSession, actor: CallEdit, call_id: int, body: FrontOfficePhoneCallUpdate
) -> FrontOfficePhoneCallRead:
    return await service.update_call(db, actor, call_id, body)


@router.delete(
    "/phone-calls/{call_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a call"
)
async def delete_call(db: DbSession, actor: CallDelete, call_id: int) -> None:
    await service.delete_call(db, actor, call_id)


# --- Postal dispatch / receive ----------------------------------------------------------------


def _postal_routes(kind: PostalKind, resource: str, label: str) -> None:
    """Register the CRUD + attachment routes of one postal register under its own path and
    permission (a dispatch permission can never reach receive records, and vice versa)."""
    base = f"/postal/{kind.value}"
    view = Depends(require_permission(resource, "view"))
    add_ = Depends(require_permission(resource, "add"))
    edit = Depends(require_permission(resource, "edit"))
    delete = Depends(require_permission(resource, "delete"))

    async def list_items(
        db: DbSession,
        params: Params,
        _: CurrentUser = view,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> Page[FrontOfficePostalRead]:
        return await service.list_postal(db, kind, params, date_from=date_from, date_to=date_to)

    async def create_item(
        db: DbSession, body: FrontOfficePostalCreate, actor: CurrentUser = add_
    ) -> FrontOfficePostalRead:
        return await service.create_postal(db, actor, kind, body)

    async def read_item(
        db: DbSession, record_id: int, _: CurrentUser = view
    ) -> FrontOfficePostalRead:
        return await service.read_postal(db, kind, record_id)

    async def update_item(
        db: DbSession, record_id: int, body: FrontOfficePostalUpdate, actor: CurrentUser = edit
    ) -> FrontOfficePostalRead:
        return await service.update_postal(db, actor, kind, record_id, body)

    async def delete_item(
        db: DbSession, storage: StorageDep, record_id: int, actor: CurrentUser = delete
    ) -> None:
        await service.delete_postal(db, storage, actor, kind, record_id)

    async def upload_attachment(
        db: DbSession, storage: StorageDep, record_id: int, file: Upload, actor: CurrentUser = edit
    ) -> FrontOfficePostalRead:
        return await service.upload_postal_attachment(db, storage, actor, kind, record_id, file)

    async def download_attachment(
        db: DbSession, storage: StorageDep, record_id: int, _: CurrentUser = view
    ) -> Response:
        return await service.postal_attachment(db, storage, kind, record_id)

    async def remove_attachment(
        db: DbSession, storage: StorageDep, record_id: int, actor: CurrentUser = edit
    ) -> FrontOfficePostalRead:
        return await service.remove_postal_attachment(db, storage, actor, kind, record_id)

    tags: list[Any] = ["front-office"]
    item = f"{base}/{{record_id}}"
    add = router.add_api_route
    add(base, list_items, methods=["GET"], response_model=Page[FrontOfficePostalRead],
        summary=f"List {label} records (sort: postal_date, reference_no)", tags=tags,
        name=f"list_postal_{kind.value}")  # fmt: skip
    add(base, create_item, methods=["POST"], response_model=FrontOfficePostalRead,
        status_code=status.HTTP_201_CREATED, summary=f"Add a {label} record", tags=tags,
        name=f"create_postal_{kind.value}")  # fmt: skip
    add(item, read_item, methods=["GET"], response_model=FrontOfficePostalRead,
        summary=f"{label.capitalize()} record", tags=tags,
        name=f"read_postal_{kind.value}")  # fmt: skip
    add(item, update_item, methods=["PATCH"], response_model=FrontOfficePostalRead,
        summary=f"Update a {label} record", tags=tags,
        name=f"update_postal_{kind.value}")  # fmt: skip
    add(item, delete_item, methods=["DELETE"], status_code=status.HTTP_204_NO_CONTENT,
        summary=f"Delete a {label} record", tags=tags,
        name=f"delete_postal_{kind.value}")  # fmt: skip
    add(f"{item}/attachment", upload_attachment, methods=["POST"],
        response_model=FrontOfficePostalRead, summary=f"Upload the {label} scan", tags=tags,
        name=f"upload_postal_{kind.value}_attachment")  # fmt: skip
    add(f"{item}/attachment", download_attachment, methods=["GET"], response_class=Response,
        responses=BINARY, summary=f"Download the {label} scan", tags=tags,
        name=f"download_postal_{kind.value}_attachment")  # fmt: skip
    add(f"{item}/attachment", remove_attachment, methods=["DELETE"],
        response_model=FrontOfficePostalRead, summary=f"Remove the {label} scan", tags=tags,
        name=f"remove_postal_{kind.value}_attachment")  # fmt: skip


_postal_routes(PostalKind.DISPATCH, "postal_dispatch", "postal dispatch")
_postal_routes(PostalKind.RECEIVE, "postal_receive", "postal receive")


# --- Complaints -------------------------------------------------------------------------------

ComplaintView = Annotated[CurrentUser, _dep("complaint", "view")]
ComplaintAdd = Annotated[CurrentUser, _dep("complaint", "add")]
ComplaintEdit = Annotated[CurrentUser, _dep("complaint", "edit")]
ComplaintDelete = Annotated[CurrentUser, _dep("complaint", "delete")]


@router.get(
    "/complaints",
    response_model=Page[FrontOfficeComplaintRead],
    summary="Complaints (sort: complaint_date, complainant_name, status, resolved_on)",
)
async def list_complaints(
    db: DbSession,
    _: ComplaintView,
    params: Params,
    status_: Annotated[ComplaintStatus | None, Query(alias="status")] = None,
    complaint_type_id: Annotated[int | None, Query(ge=1)] = None,
    source_id: Annotated[int | None, Query(ge=1)] = None,
    assigned_staff_id: Annotated[int | None, Query(ge=1)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[FrontOfficeComplaintRead]:
    return await service.list_complaints(
        db,
        params,
        status=status_,
        complaint_type_id=complaint_type_id,
        source_id=source_id,
        assigned_staff_id=assigned_staff_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.post(
    "/complaints",
    response_model=FrontOfficeComplaintRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a complaint",
)
async def create_complaint(
    db: DbSession, actor: ComplaintAdd, body: FrontOfficeComplaintCreate
) -> FrontOfficeComplaintRead:
    return await service.create_complaint(db, actor, body)


@router.get(
    "/complaints/{complaint_id}", response_model=FrontOfficeComplaintRead, summary="Complaint"
)
async def read_complaint(
    db: DbSession, _: ComplaintView, complaint_id: int
) -> FrontOfficeComplaintRead:
    return await service.read_complaint(db, complaint_id)


@router.patch(
    "/complaints/{complaint_id}",
    response_model=FrontOfficeComplaintRead,
    summary="Update a complaint (status, action taken, resolution)",
)
async def update_complaint(
    db: DbSession, actor: ComplaintEdit, complaint_id: int, body: FrontOfficeComplaintUpdate
) -> FrontOfficeComplaintRead:
    return await service.update_complaint(db, actor, complaint_id, body)


@router.delete(
    "/complaints/{complaint_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a complaint (and its attachment)",
)
async def delete_complaint(
    db: DbSession, actor: ComplaintDelete, storage: StorageDep, complaint_id: int
) -> None:
    await service.delete_complaint(db, storage, actor, complaint_id)


@router.post(
    "/complaints/{complaint_id}/attachment",
    response_model=FrontOfficeComplaintRead,
    summary="Upload or replace the complaint attachment",
)
async def upload_complaint_attachment(
    db: DbSession, actor: ComplaintEdit, storage: StorageDep, complaint_id: int, file: Upload
) -> FrontOfficeComplaintRead:
    return await service.upload_complaint_attachment(db, storage, actor, complaint_id, file)


@router.get(
    "/complaints/{complaint_id}/attachment",
    response_class=Response,
    responses=BINARY,
    summary="Download the complaint attachment",
)
async def download_complaint_attachment(
    db: DbSession, _: ComplaintView, storage: StorageDep, complaint_id: int
) -> Response:
    return await service.complaint_attachment(db, storage, complaint_id)


@router.delete(
    "/complaints/{complaint_id}/attachment",
    response_model=FrontOfficeComplaintRead,
    summary="Remove the complaint attachment",
)
async def remove_complaint_attachment(
    db: DbSession, actor: ComplaintEdit, storage: StorageDep, complaint_id: int
) -> FrontOfficeComplaintRead:
    return await service.remove_complaint_attachment(db, storage, actor, complaint_id)
