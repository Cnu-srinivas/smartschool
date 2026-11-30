"""Multi-class students (additional class-sections per academic year)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.deps import AcademicYearDep, CurrentUser, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.modules.multi_class import service
from app.modules.multi_class.schemas import (
    MultiClassEnrollmentCreate,
    MultiClassEnrollmentRead,
    MultiClassSetResult,
    MultiClassSetSections,
    MultiClassStudentRead,
)

router = APIRouter(tags=["multi-class"])
Params = Annotated[PageParams, Depends(page_params)]
CanView = Annotated[CurrentUser, Depends(require_permission("multi_class_student", "view"))]
CanAdd = Annotated[CurrentUser, Depends(require_permission("multi_class_student", "add"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("multi_class_student", "edit"))]
CanDelete = Annotated[CurrentUser, Depends(require_permission("multi_class_student", "delete"))]


@router.get(
    "/multi-class-students",
    response_model=Page[MultiClassStudentRead],
    summary="Students with additional class-sections (or every enrolled student)",
)
async def list_students(
    db: DbSession,
    _: CanView,
    params: Params,
    year: AcademicYearDep,
    class_section_id: int | None = None,
    only_multi_class: bool = True,
) -> Page[MultiClassStudentRead]:
    return await service.list_students(
        db, params, year, class_section_id=class_section_id, only_multi_class=only_multi_class
    )


@router.get(
    "/multi-class-students/{student_id}",
    response_model=MultiClassStudentRead,
    summary="A student's primary and additional class-sections",
)
async def read_student(
    db: DbSession, _: CanView, student_id: int, year: AcademicYearDep
) -> MultiClassStudentRead:
    return await service.read_student(db, student_id, year)


@router.put(
    "/multi-class-students/{student_id}",
    response_model=MultiClassSetResult,
    summary="Replace a student's additional class-sections for the year",
)
async def set_sections(
    db: DbSession,
    actor: CanEdit,
    student_id: int,
    year: AcademicYearDep,
    body: MultiClassSetSections,
) -> MultiClassSetResult:
    return await service.set_sections(db, actor, student_id, year, body)


@router.post(
    "/multi-class-enrollments",
    response_model=MultiClassEnrollmentRead,
    status_code=201,
    summary="Add an additional class-section",
)
async def add_enrollment(
    db: DbSession, actor: CanAdd, year: AcademicYearDep, body: MultiClassEnrollmentCreate
) -> MultiClassEnrollmentRead:
    return await service.add_enrollment(db, actor, year, body)


@router.delete(
    "/multi-class-enrollments/{row_id}",
    status_code=204,
    summary="Remove an additional class-section (the enrollment is untouched)",
)
async def delete_enrollment(db: DbSession, actor: CanDelete, row_id: int) -> None:
    await service.delete_enrollment(db, actor, row_id)
