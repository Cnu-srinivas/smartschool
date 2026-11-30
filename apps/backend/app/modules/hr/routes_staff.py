"""Staff directory, departments, designations, HR settings and the staff report."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_staff_user,
)
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.core_staff.models import ContractType, Department, Designation
from app.modules.hr import reports_service, staff_service
from app.modules.hr.common import get_hr_settings, update_hr_settings
from app.modules.hr.schemas import (
    DisabledStaffItem,
    HrSettings,
    HrSettingsUpdate,
    MasterCreate,
    MasterRead,
    MasterUpdate,
    SignedUrl,
    StaffAccountCreate,
    StaffAccountUpdate,
    StaffCreate,
    StaffDisable,
    StaffDocumentRead,
    StaffEnable,
    StaffIdCard,
    StaffImportReport,
    StaffListItem,
    StaffRead,
    StaffReport,
    StaffUpdate,
    TimelineCreate,
    TimelineRead,
    TimelineUpdate,
)

router = APIRouter()
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
StaffUser = Annotated[CurrentUser, Depends(require_staff_user())]


def csv_response(content: str, filename: str) -> Response:
    return Response(
        content="﻿" + content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- HR settings ------------------------------------------------------------------------------


@router.get(
    "/hr/settings",
    response_model=HrSettings,
    tags=["hr"],
    summary="HR settings (weekends, tax %, staff ID prefix)",
)
async def read_settings(db: DbSession, _: StaffUser) -> HrSettings:
    return await get_hr_settings(db)


@router.put("/hr/settings", response_model=HrSettings, tags=["hr"], summary="Update HR settings")
async def write_settings(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("general_setting", "edit"))],
    body: HrSettingsUpdate,
) -> HrSettings:
    return await update_hr_settings(db, actor, body)


# --- Departments / designations ---------------------------------------------------------------


def _master_routes(
    path: str, model: type[Department] | type[Designation], key: str, label: str
) -> None:
    can_view = Annotated[CurrentUser, Depends(require_permission(key, "view"))]
    can_add = Annotated[CurrentUser, Depends(require_permission(key, "add"))]
    can_edit = Annotated[CurrentUser, Depends(require_permission(key, "edit"))]
    can_delete = Annotated[CurrentUser, Depends(require_permission(key, "delete"))]

    async def list_items(
        db: DbSession, _: can_view, params: Params, is_active: bool | None = None
    ) -> Page[MasterRead]:
        return await staff_service.list_masters(db, model, params, is_active)

    async def create_item(db: DbSession, actor: can_add, body: MasterCreate) -> MasterRead:
        return await staff_service.create_master(db, actor, model, body)

    async def update_item(
        db: DbSession, actor: can_edit, item_id: int, body: MasterUpdate
    ) -> MasterRead:
        return await staff_service.update_master(db, actor, model, item_id, body)

    async def delete_item(db: DbSession, actor: can_delete, item_id: int) -> None:
        await staff_service.delete_master(db, actor, model, item_id)

    tags: list[str | object] = ["hr"]
    router.add_api_route(
        path,
        list_items,
        methods=["GET"],
        response_model=Page[MasterRead],
        summary=f"List {label}s",
        tags=tags,
    )
    router.add_api_route(
        path,
        create_item,
        methods=["POST"],
        response_model=MasterRead,
        status_code=201,
        summary=f"Create a {label}",
        tags=tags,
    )
    router.add_api_route(
        f"{path}/{{item_id}}",
        update_item,
        methods=["PATCH"],
        response_model=MasterRead,
        summary=f"Update a {label}",
        tags=tags,
    )
    router.add_api_route(
        f"{path}/{{item_id}}",
        delete_item,
        methods=["DELETE"],
        status_code=204,
        summary=f"Delete a {label} (refused while staff use it)",
        tags=tags,
    )


_master_routes("/departments", Department, "department", "department")
_master_routes("/designations", Designation, "designation", "designation")


# --- Staff: static paths first ----------------------------------------------------------------


@router.get(
    "/staff",
    response_model=Page[StaffListItem],
    tags=["hr"],
    summary="Staff directory (active staff)",
)
async def list_staff(
    db: DbSession,
    _: Annotated[CurrentUser, Depends(require_permission("staff", "view"))],
    params: Params,
    department_id: int | None = None,
    designation_id: int | None = None,
    role_id: int | None = None,
    contract_type: ContractType | None = None,
) -> Page[StaffListItem]:
    return await staff_service.list_staff(
        db,
        params,
        department_id=department_id,
        designation_id=designation_id,
        role_id=role_id,
        contract_type=contract_type,
    )


@router.get(
    "/staff/disabled",
    response_model=Page[DisabledStaffItem],
    tags=["hr"],
    summary="Disabled staff with reason and date",
)
async def list_disabled(
    db: DbSession,
    _: Annotated[CurrentUser, Depends(require_permission("disable_staff", "view"))],
    params: Params,
    department_id: int | None = None,
) -> Page[DisabledStaffItem]:
    return await staff_service.list_disabled_staff(db, params, department_id)


@router.get("/staff/me", response_model=StaffRead, tags=["hr"], summary="My staff profile")
async def my_profile(db: DbSession, actor: StaffUser) -> StaffRead:
    return await staff_service.get_my_profile(db, actor)


@router.get(
    "/staff/import/template",
    response_class=Response,
    tags=["hr"],
    summary="Sample CSV for the staff import",
    responses={200: {"content": {"text/csv": {}}}},
)
async def import_template(
    _: Annotated[CurrentUser, Depends(require_permission("staff", "add"))],
) -> Response:
    return csv_response(staff_service.import_template(), "staff-import-template.csv")


@router.post(
    "/staff/import",
    response_model=StaffImportReport,
    tags=["hr"],
    summary="Import staff from CSV (all-or-nothing, with a validation report)",
)
async def import_staff(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "add"))],
    file: Annotated[UploadFile, File()],
    dry_run: Annotated[bool, Form()] = False,
) -> StaffImportReport:
    return await staff_service.import_staff(db, actor, file, dry_run=dry_run)


@router.post(
    "/staff", response_model=StaffRead, status_code=201, tags=["hr"], summary="Add a staff member"
)
async def create_staff(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "add"))],
    body: StaffCreate,
) -> StaffRead:
    return await staff_service.create_staff(db, actor, body)


# --- Staff: one record ------------------------------------------------------------------------


@router.get(
    "/staff/{staff_id}",
    response_model=StaffRead,
    tags=["hr"],
    summary="Staff profile (other staff need staff_profile_other:view)",
)
async def get_staff(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "view"))],
    staff_id: int,
) -> StaffRead:
    return await staff_service.get_staff_profile(db, actor, staff_id)


@router.patch(
    "/staff/{staff_id}", response_model=StaffRead, tags=["hr"], summary="Edit a staff member"
)
async def update_staff(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "edit"))],
    staff_id: int,
    body: StaffUpdate,
) -> StaffRead:
    return await staff_service.update_staff(db, actor, staff_id, body)


@router.delete(
    "/staff/{staff_id}",
    status_code=204,
    tags=["hr"],
    summary="Delete a disabled staff member (soft delete)",
)
async def delete_staff(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "delete"))],
    staff_id: int,
) -> None:
    await staff_service.delete_staff(db, actor, staff_id)


@router.post(
    "/staff/{staff_id}/disable",
    response_model=StaffRead,
    tags=["hr"],
    summary="Disable a staff member (reason + date; deactivates the login)",
)
async def disable_staff(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("disable_staff", "edit"))],
    staff_id: int,
    body: StaffDisable,
) -> StaffRead:
    return await staff_service.disable_staff(db, actor, staff_id, body)


@router.post(
    "/staff/{staff_id}/enable",
    response_model=StaffRead,
    tags=["hr"],
    summary="Re-enable a staff member",
)
async def enable_staff(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("disable_staff", "edit"))],
    staff_id: int,
    body: StaffEnable,
) -> StaffRead:
    return await staff_service.enable_staff(db, actor, staff_id, body)


@router.post(
    "/staff/{staff_id}/login-account",
    response_model=StaffRead,
    status_code=201,
    tags=["hr"],
    summary="Create the staff member's login with a role (no escalation)",
)
async def create_account(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("user_account", "add"))],
    staff_id: int,
    body: StaffAccountCreate,
) -> StaffRead:
    return await staff_service.create_account(db, actor, staff_id, body)


@router.patch(
    "/staff/{staff_id}/login-account",
    response_model=StaffRead,
    tags=["hr"],
    summary="Change the login's role or active flag (no escalation)",
)
async def update_account(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("user_account", "edit"))],
    staff_id: int,
    body: StaffAccountUpdate,
) -> StaffRead:
    return await staff_service.update_account(db, actor, staff_id, body)


@router.post(
    "/staff/{staff_id}/photo",
    response_model=StaffRead,
    tags=["hr"],
    summary="Upload the staff photo",
)
async def upload_photo(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "edit"))],
    storage: StorageDep,
    staff_id: int,
    file: Annotated[UploadFile, File()],
) -> StaffRead:
    return await staff_service.upload_photo(db, storage, actor, staff_id, file)


@router.get(
    "/staff/{staff_id}/photo-url",
    response_model=SignedUrl,
    tags=["hr"],
    summary="Short-lived URL of the staff photo",
)
async def photo_url(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "view"))],
    staff_id: int,
) -> SignedUrl:
    return await staff_service.photo_url(db, actor, staff_id)


@router.get(
    "/staff/{staff_id}/id-card",
    response_model=StaffIdCard,
    tags=["hr"],
    summary="Data for the staff ID card",
)
async def id_card(
    db: DbSession,
    _: Annotated[
        CurrentUser, Depends(require_any_permission("staff:view", "generate_staff_id_card:view"))
    ],
    staff_id: int,
) -> StaffIdCard:
    return await staff_service.id_card(db, staff_id)


@router.get(
    "/staff/{staff_id}/documents",
    response_model=list[StaffDocumentRead],
    tags=["hr"],
    summary="Staff documents",
)
async def list_documents(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "view"))],
    staff_id: int,
) -> list[StaffDocumentRead]:
    return await staff_service.list_documents(db, actor, staff_id)


@router.post(
    "/staff/{staff_id}/documents",
    response_model=StaffDocumentRead,
    status_code=201,
    tags=["hr"],
    summary="Upload a staff document",
)
async def add_document(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "edit"))],
    storage: StorageDep,
    staff_id: int,
    title: Annotated[str, Form(min_length=1, max_length=150)],
    file: Annotated[UploadFile, File()],
) -> StaffDocumentRead:
    return await staff_service.add_document(db, storage, actor, staff_id, title, file)


@router.get(
    "/staff/{staff_id}/documents/{doc_id}/url",
    response_model=SignedUrl,
    tags=["hr"],
    summary="Short-lived download URL of a staff document",
)
async def document_url(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "view"))],
    staff_id: int,
    doc_id: int,
) -> SignedUrl:
    return await staff_service.document_url(db, actor, staff_id, doc_id)


@router.delete(
    "/staff/{staff_id}/documents/{doc_id}",
    status_code=204,
    tags=["hr"],
    summary="Delete a staff document",
)
async def delete_document(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff", "edit"))],
    staff_id: int,
    doc_id: int,
) -> None:
    await staff_service.delete_document(db, actor, staff_id, doc_id)


# --- Timeline ---------------------------------------------------------------------------------


@router.get(
    "/staff/{staff_id}/timeline",
    response_model=list[TimelineRead],
    tags=["hr"],
    summary="Staff timeline (own visible entries without staff_timeline:view)",
)
async def list_timeline(db: DbSession, actor: StaffUser, staff_id: int) -> list[TimelineRead]:
    return await staff_service.list_timeline(db, actor, staff_id)


@router.post(
    "/staff/{staff_id}/timeline",
    response_model=TimelineRead,
    status_code=201,
    tags=["hr"],
    summary="Add a timeline entry (optional attachment)",
)
async def create_timeline(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff_timeline", "add"))],
    storage: StorageDep,
    staff_id: int,
    title: Annotated[str, Form(min_length=1, max_length=200)],
    entry_date: Annotated[date, Form()],
    description: Annotated[str | None, Form(max_length=5000)] = None,
    visible_to_staff: Annotated[bool, Form()] = False,
    file: Annotated[UploadFile | None, File()] = None,
) -> TimelineRead:
    data = TimelineCreate(
        title=title,
        entry_date=entry_date,
        description=description,
        visible_to_staff=visible_to_staff,
    )
    return await staff_service.create_timeline(db, storage, actor, staff_id, data, file)


@router.patch(
    "/staff/{staff_id}/timeline/{entry_id}",
    response_model=TimelineRead,
    tags=["hr"],
    summary="Edit a timeline entry",
)
async def update_timeline(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff_timeline", "edit"))],
    staff_id: int,
    entry_id: int,
    body: TimelineUpdate,
) -> TimelineRead:
    return await staff_service.update_timeline(db, actor, staff_id, entry_id, body)


@router.delete(
    "/staff/{staff_id}/timeline/{entry_id}",
    status_code=204,
    tags=["hr"],
    summary="Delete a timeline entry",
)
async def delete_timeline(
    db: DbSession,
    actor: Annotated[CurrentUser, Depends(require_permission("staff_timeline", "delete"))],
    staff_id: int,
    entry_id: int,
) -> None:
    await staff_service.delete_timeline(db, actor, staff_id, entry_id)


@router.get(
    "/staff/{staff_id}/timeline/{entry_id}/file-url",
    response_model=SignedUrl,
    tags=["hr"],
    summary="Short-lived URL of a timeline attachment",
)
async def timeline_file_url(
    db: DbSession, actor: StaffUser, staff_id: int, entry_id: int
) -> SignedUrl:
    return await staff_service.timeline_file_url(db, actor, staff_id, entry_id)


# --- Staff report -----------------------------------------------------------------------------


@router.get(
    "/hr/reports/staff",
    response_model=StaffReport,
    tags=["hr"],
    summary="Staff report (add ?format=csv for CSV)",
    responses={200: {"content": {"text/csv": {}}}},
)
async def staff_report(
    db: DbSession,
    _: Annotated[CurrentUser, Depends(require_permission("staff_report", "view"))],
    year: AcademicYearDep,
    status_filter: Annotated[
        Literal["active", "disabled", "all"], Query(alias="status")
    ] = "active",
    joined_from: date | None = None,
    joined_to: date | None = None,
    department_id: int | None = None,
    designation_id: int | None = None,
    role_id: int | None = None,
    format: Literal["json", "csv"] = "json",
) -> StaffReport | Response:
    report = await reports_service.staff_report(
        db, year, status=status_filter, joined_from=joined_from, joined_to=joined_to,
        department_id=department_id, designation_id=designation_id, role_id=role_id,
    )  # fmt: skip
    if format == "csv":
        return csv_response(reports_service.staff_report_csv(report), "staff-report.csv")
    return report
