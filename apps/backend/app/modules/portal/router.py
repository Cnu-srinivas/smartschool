"""Portal aggregation API (students and parents only; ownership checked in the service)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import Response

from app.core.deps import AcademicYearDep, CurrentUser, DbSession, require_portal_user
from app.core.storage import Storage, get_storage
from app.modules.portal import service
from app.modules.portal.schemas import (
    PortalAdmitCard,
    PortalDashboard,
    PortalProfile,
    PortalTimetable,
    PortalUploadRead,
)

router = APIRouter(prefix="/portal", tags=["portal"])

Portal = Annotated[CurrentUser, Depends(require_portal_user())]
StorageDep = Annotated[Storage, Depends(get_storage)]

_BINARY: dict[int | str, dict[str, Any]] = {200: {"content": {"application/octet-stream": {}}}}
_PDF: dict[int | str, dict[str, Any]] = {200: {"content": {"application/pdf": {}}}}


@router.get(
    "/students/{student_id}/summary",
    response_model=PortalDashboard,
    summary="Dashboard summary of the student / linked child",
)
async def get_summary(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int
) -> PortalDashboard:
    return await service.dashboard(db, current, student_id, year)


@router.get(
    "/students/{student_id}/profile",
    response_model=PortalProfile,
    summary="Read-only profile of the student / linked child",
)
async def get_profile(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int
) -> PortalProfile:
    return await service.profile(db, current, student_id, year)


@router.get(
    "/students/{student_id}/documents/{document_id}/download",
    response_class=Response,
    responses=_BINARY,
    summary="Download one of the student's documents",
)
async def download_document(
    db: DbSession, current: Portal, storage: StorageDep, student_id: int, document_id: int
) -> Response:
    return await service.document_file(db, storage, current, student_id, document_id)


@router.get(
    "/students/{student_id}/timeline/{entry_id}/file",
    response_class=Response,
    responses=_BINARY,
    summary="Download the attachment of a visible timeline entry",
)
async def download_timeline_file(
    db: DbSession, current: Portal, storage: StorageDep, student_id: int, entry_id: int
) -> Response:
    return await service.timeline_file(db, storage, current, student_id, entry_id)


@router.get(
    "/students/{student_id}/timetable",
    response_model=PortalTimetable,
    summary="Weekly class timetable of the student / linked child",
)
async def get_timetable(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int
) -> PortalTimetable:
    return await service.timetable(db, current, student_id, year)


@router.get(
    "/students/{student_id}/admit-cards",
    response_model=list[PortalAdmitCard],
    summary="Exams with a schedule the student is assigned to (admit cards)",
)
async def list_admit_cards(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int
) -> list[PortalAdmitCard]:
    return await service.admit_cards(db, current, student_id, year)


@router.get(
    "/students/{student_id}/admit-cards/{exam_id}/admit-card.pdf",
    response_class=Response,
    responses=_PDF,
    summary="Admit card PDF (only the requesting student's card)",
)
async def admit_card_pdf(
    db: DbSession,
    current: Portal,
    storage: StorageDep,
    year: AcademicYearDep,
    student_id: int,
    exam_id: int,
) -> Response:
    pdf = await service.admit_card_pdf(db, storage, current, student_id, exam_id, year)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="admit-card-{exam_id}.pdf"'},
    )


@router.get(
    "/students/{student_id}/leave-requests/{leave_id}/document",
    response_class=Response,
    responses=_BINARY,
    summary="Download the document attached to a leave request",
)
async def download_leave_document(
    db: DbSession, current: Portal, storage: StorageDep, student_id: int, leave_id: int
) -> Response:
    return await service.leave_document(db, storage, current, student_id, leave_id)


@router.post(
    "/uploads",
    response_model=PortalUploadRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload an attachment (PDF, image or Word; validated) for a later portal request",
)
async def upload_attachment(
    db: DbSession,
    current: Portal,
    storage: StorageDep,
    file: Annotated[UploadFile, File()],
) -> PortalUploadRead:
    return await service.upload(db, storage, current, file)
