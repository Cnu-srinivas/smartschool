from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.core.rate_limit import RateLimiter, get_rate_limiter
from app.core.storage import Storage, get_storage
from app.modules.admissions import service
from app.modules.admissions.models import AdmissionStatus
from app.modules.admissions.schemas import (
    AdmissionListItem,
    AdmissionRead,
    AdmissionSettingsRead,
    AdmissionSettingsUpdate,
    ApplicationUpdate,
    ApproveRequest,
    ApproveResult,
    PublicForm,
    PublicStatus,
    RejectRequest,
    StatusCheck,
    SubmitResult,
)
from app.workers.queue import JobQueue, get_queue

router = APIRouter()
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
LimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
CanView = Annotated[CurrentUser, Depends(require_permission("online_admission", "view"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("online_admission", "edit"))]
CanDelete = Annotated[CurrentUser, Depends(require_permission("online_admission", "delete"))]

# --- Public (no authentication; rate-limited) ----------------------------------------------

public = APIRouter(prefix="/public/admissions", tags=["online-admission (public)"])


@public.get("/form", response_model=PublicForm, summary="Public application form configuration")
async def public_form(db: DbSession) -> PublicForm:
    return await service.public_form(db)


@public.post(
    "",
    response_model=SubmitResult,
    status_code=status.HTTP_201_CREATED,
    summary="Submit an application (multipart: `data` JSON + optional photo/documents)",
)
async def submit_application(
    db: DbSession,
    storage: StorageDep,
    limiter: LimiterDep,
    queue: QueueDep,
    data: Annotated[str, Form(max_length=50_000, description="ApplicationSubmit as JSON")],
    photo: Annotated[UploadFile | None, File()] = None,
    documents: Annotated[list[UploadFile] | None, File()] = None,
) -> SubmitResult:
    return await service.submit(db, storage, limiter, queue, data, photo, documents or [])


@public.post(
    "/status",
    response_model=PublicStatus,
    summary="Check an application's status (reference number + date of birth)",
)
async def application_status(db: DbSession, limiter: LimiterDep, body: StatusCheck) -> PublicStatus:
    return await service.check_status(db, limiter, body)


# --- Admin ---------------------------------------------------------------------------------

admin = APIRouter(prefix="/admissions", tags=["online-admission"])


@admin.get("/settings", response_model=AdmissionSettingsRead, summary="Online admission settings")
async def get_settings(db: DbSession, _: CanView) -> AdmissionSettingsRead:
    return await service.read_settings(db)


@admin.put(
    "/settings", response_model=AdmissionSettingsRead, summary="Update online admission settings"
)
async def update_settings(
    db: DbSession, actor: CanEdit, body: AdmissionSettingsUpdate
) -> AdmissionSettingsRead:
    return await service.update_settings(db, actor, body)


@admin.get("", response_model=Page[AdmissionListItem], summary="List applications")
async def list_admissions(
    db: DbSession,
    _: CanView,
    params: Params,
    status: Annotated[AdmissionStatus | None, Query()] = None,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    academic_year_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[AdmissionListItem]:
    return await service.list_admissions(db, params, status, class_section_id, academic_year_id)


@admin.get("/{admission_id}", response_model=AdmissionRead, summary="Application details")
async def get_admission(db: DbSession, _: CanView, admission_id: int) -> AdmissionRead:
    return await service.read_admission(db, admission_id)


@admin.patch("/{admission_id}", response_model=AdmissionRead, summary="Correct an application")
async def update_admission(
    db: DbSession, actor: CanEdit, admission_id: int, body: ApplicationUpdate
) -> AdmissionRead:
    return await service.update_admission(db, actor, admission_id, body)


@admin.post(
    "/{admission_id}/approve",
    response_model=ApproveResult,
    summary="Approve: create student + enrollment + logins (one transaction)",
)
async def approve_admission(
    db: DbSession, actor: CanEdit, queue: QueueDep, admission_id: int, body: ApproveRequest
) -> ApproveResult:
    return await service.approve(db, actor, admission_id, body, queue)


@admin.post("/{admission_id}/reject", response_model=AdmissionRead, summary="Reject with reason")
async def reject_admission(
    db: DbSession, actor: CanEdit, admission_id: int, body: RejectRequest
) -> AdmissionRead:
    return await service.reject(db, actor, admission_id, body)


@admin.delete(
    "/{admission_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete an application"
)
async def delete_admission(db: DbSession, actor: CanDelete, admission_id: int) -> None:
    await service.delete_admission(db, actor, admission_id)


router.include_router(public)
router.include_router(admin)
