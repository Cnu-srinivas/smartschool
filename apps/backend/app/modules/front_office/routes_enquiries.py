"""Admission enquiry endpoints (``/front-office/enquiries``)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.modules.dashboard.helpers import month_end, month_start
from app.modules.dashboard.service import school_today
from app.modules.front_office import enquiry_service as service
from app.modules.front_office.models import EnquiryStatus
from app.modules.front_office.schemas import (
    FrontOfficeEnquiryConvert,
    FrontOfficeEnquiryCreate,
    FrontOfficeEnquiryRead,
    FrontOfficeEnquiryStats,
    FrontOfficeEnquiryUpdate,
    FrontOfficeFollowUpCreate,
    FrontOfficeFollowUpRead,
)

router = APIRouter(prefix="/front-office/enquiries", tags=["front-office"])
Params = Annotated[PageParams, Depends(page_params)]
CanView = Annotated[CurrentUser, Depends(require_permission("admission_enquiry", "view"))]
CanAdd = Annotated[CurrentUser, Depends(require_permission("admission_enquiry", "add"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("admission_enquiry", "edit"))]
CanDelete = Annotated[CurrentUser, Depends(require_permission("admission_enquiry", "delete"))]
FollowView = Annotated[
    CurrentUser, Depends(require_permission("admission_enquiry_follow_up", "view"))
]
FollowAdd = Annotated[
    CurrentUser, Depends(require_permission("admission_enquiry_follow_up", "add"))
]
FollowDelete = Annotated[
    CurrentUser, Depends(require_permission("admission_enquiry_follow_up", "delete"))
]


@router.get(
    "",
    response_model=Page[FrontOfficeEnquiryRead],
    summary="List admission enquiries (sort: enquiry_date, name, next_follow_up_date, status)",
)
async def list_enquiries(
    db: DbSession,
    _: CanView,
    params: Params,
    status_: Annotated[EnquiryStatus | None, Query(alias="status")] = None,
    class_id: Annotated[int | None, Query(ge=1)] = None,
    source_id: Annotated[int | None, Query(ge=1)] = None,
    reference_id: Annotated[int | None, Query(ge=1)] = None,
    assigned_staff_id: Annotated[int | None, Query(ge=1)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    follow_up_due: Annotated[
        bool, Query(description="Only open leads whose next follow-up is today or overdue")
    ] = False,
    phone: Annotated[str | None, Query(max_length=30, description="Exact phone match")] = None,
) -> Page[FrontOfficeEnquiryRead]:
    return await service.list_enquiries(
        db,
        params,
        status=status_,
        class_id=class_id,
        source_id=source_id,
        reference_id=reference_id,
        assigned_staff_id=assigned_staff_id,
        date_from=date_from,
        date_to=date_to,
        follow_up_due=follow_up_due,
        phone=phone,
    )


@router.get(
    "/stats",
    response_model=FrontOfficeEnquiryStats,
    summary="Enquiry counts per status (default: this month) and follow-ups due",
)
async def enquiry_stats(
    db: DbSession, _: CanView, date_from: date | None = None, date_to: date | None = None
) -> FrontOfficeEnquiryStats:
    today = await school_today(db)
    return await service.stats(db, date_from or month_start(today), date_to or month_end(today))


@router.post(
    "",
    response_model=FrontOfficeEnquiryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record an admission enquiry",
)
async def create_enquiry(
    db: DbSession, actor: CanAdd, body: FrontOfficeEnquiryCreate
) -> FrontOfficeEnquiryRead:
    return await service.create_enquiry(db, actor, body)


@router.get("/{enquiry_id}", response_model=FrontOfficeEnquiryRead, summary="Enquiry details")
async def read_enquiry(db: DbSession, _: CanView, enquiry_id: int) -> FrontOfficeEnquiryRead:
    return await service.read_enquiry(db, enquiry_id)


@router.patch(
    "/{enquiry_id}",
    response_model=FrontOfficeEnquiryRead,
    summary="Update an enquiry (including its status)",
)
async def update_enquiry(
    db: DbSession, actor: CanEdit, enquiry_id: int, body: FrontOfficeEnquiryUpdate
) -> FrontOfficeEnquiryRead:
    return await service.update_enquiry(db, actor, enquiry_id, body)


@router.delete(
    "/{enquiry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an enquiry (converted enquiries are kept)",
)
async def delete_enquiry(db: DbSession, actor: CanDelete, enquiry_id: int) -> None:
    await service.delete_enquiry(db, actor, enquiry_id)


@router.post(
    "/{enquiry_id}/convert",
    response_model=FrontOfficeEnquiryRead,
    summary="Convert into an online admission application and mark the enquiry won",
)
async def convert_enquiry(
    db: DbSession, actor: CanEdit, enquiry_id: int, body: FrontOfficeEnquiryConvert
) -> FrontOfficeEnquiryRead:
    return await service.convert(db, actor, enquiry_id, body)


@router.get(
    "/{enquiry_id}/follow-ups",
    response_model=Page[FrontOfficeFollowUpRead],
    summary="Follow-up timeline of an enquiry (newest first)",
)
async def list_follow_ups(
    db: DbSession, _: FollowView, params: Params, enquiry_id: int
) -> Page[FrontOfficeFollowUpRead]:
    return await service.list_follow_ups(db, enquiry_id, params)


@router.post(
    "/{enquiry_id}/follow-ups",
    response_model=FrontOfficeEnquiryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a follow-up (moves the enquiry's next follow-up date)",
)
async def add_follow_up(
    db: DbSession, actor: FollowAdd, enquiry_id: int, body: FrontOfficeFollowUpCreate
) -> FrontOfficeEnquiryRead:
    return await service.add_follow_up(db, actor, enquiry_id, body)


@router.delete(
    "/{enquiry_id}/follow-ups/{follow_up_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a follow-up",
)
async def delete_follow_up(
    db: DbSession, actor: FollowDelete, enquiry_id: int, follow_up_id: int
) -> None:
    await service.delete_follow_up(db, actor, enquiry_id, follow_up_id)
