"""Student CV API (staff + portal). Auto-discovered by ``app.main``."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_portal_user,
)
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.certificates.rendering import pdf_response
from app.modules.student_cv import service
from app.modules.student_cv.schemas import (
    CvBulkDownload,
    CvData,
    CvRead,
    CvSettings,
    CvSettingsUpdate,
    CvStudentListItem,
    PortalCvRead,
)

router = APIRouter()
staff = APIRouter(prefix="/student-cv", tags=["student-cv"])
portal = APIRouter(prefix="/portal/students/{student_id}/cv", tags=["portal", "student-cv"])

Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
PDF: dict[int | str, dict[str, Any]] = {200: {"content": {"application/pdf": {}}}}
AnyCv = Annotated[
    CurrentUser,
    Depends(require_any_permission("cv_setting:view", "cv_build:view", "cv_download:view")),
]
SettingEdit = Annotated[CurrentUser, Depends(require_permission("cv_setting", "edit"))]
ViewCv = Annotated[
    CurrentUser, Depends(require_any_permission("cv_build:view", "cv_download:view"))
]
BuildAdd = Annotated[CurrentUser, Depends(require_permission("cv_build", "add"))]
BuildDelete = Annotated[CurrentUser, Depends(require_permission("cv_build", "delete"))]
Download = Annotated[CurrentUser, Depends(require_permission("cv_download", "view"))]
Portal = Annotated[CurrentUser, Depends(require_portal_user())]


@staff.get("/settings", response_model=CvSettings, summary="CV settings")
async def get_settings(db: DbSession, _: AnyCv) -> CvSettings:
    return await service.get_settings(db)


@staff.put("/settings", response_model=CvSettings, summary="Update CV settings")
async def update_settings(db: DbSession, actor: SettingEdit, body: CvSettingsUpdate) -> CvSettings:
    return await service.update_settings(db, actor, body)


@staff.get(
    "/students", response_model=Page[CvStudentListItem], summary="Students and their CV status"
)
async def list_students(
    db: DbSession,
    _: ViewCv,
    year: AcademicYearDep,
    params: Params,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    has_cv: bool | None = None,
) -> Page[CvStudentListItem]:
    return await service.list_students(
        db, year, params, class_section_id=class_section_id, has_cv=has_cv
    )


@staff.post(
    "/download",
    response_class=Response,
    responses=PDF,
    summary="CVs of several students in one PDF",
)
async def bulk_download(
    db: DbSession, _: Download, storage: StorageDep, year: AcademicYearDep, body: CvBulkDownload
) -> Response:
    content = await service.cv_pdf(db, storage, body.student_ids, year.id)
    return pdf_response(content, "student-cvs.pdf")


@staff.get("/students/{student_id}", response_model=CvRead, summary="A student's CV")
async def get_cv(db: DbSession, _: ViewCv, year: AcademicYearDep, student_id: int) -> CvRead:
    return await service.read_cv(db, student_id, year)


@staff.put("/students/{student_id}", response_model=CvRead, summary="Save a student's CV")
async def save_cv(
    db: DbSession, actor: BuildAdd, year: AcademicYearDep, student_id: int, body: CvData
) -> CvRead:
    return await service.save_cv(db, actor, student_id, year.id, body)


@staff.delete(
    "/students/{student_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a student's CV data",
)
async def delete_cv(db: DbSession, actor: BuildDelete, student_id: int) -> Response:
    await service.delete_cv(db, actor, student_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@staff.get(
    "/students/{student_id}/pdf",
    response_class=Response,
    responses=PDF,
    summary="Download a student's CV (PDF)",
)
async def cv_pdf(
    db: DbSession, _: Download, storage: StorageDep, year: AcademicYearDep, student_id: int
) -> Response:
    await service.read_cv(db, student_id, year)  # 404 for unknown students
    content = await service.cv_pdf(db, storage, [student_id], year.id)
    return pdf_response(content, f"cv-{student_id}.pdf")


@portal.get("", response_model=PortalCvRead, summary="Own / child's CV (portal)")
async def portal_get(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int
) -> PortalCvRead:
    return await service.portal_read(db, current, student_id, year)


@portal.put("", response_model=PortalCvRead, summary="Edit own CV (students, when allowed)")
async def portal_put(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int, body: CvData
) -> PortalCvRead:
    return await service.portal_save(db, current, student_id, year, body)


@portal.get(
    "/pdf",
    response_class=Response,
    responses=PDF,
    summary="Download own / child's CV (portal, when allowed)",
)
async def portal_pdf(
    db: DbSession, current: Portal, storage: StorageDep, year: AcademicYearDep, student_id: int
) -> Response:
    content = await service.portal_pdf(db, storage, current, student_id, year)
    return pdf_response(content, f"cv-{student_id}.pdf")


router.include_router(staff)
router.include_router(portal)
