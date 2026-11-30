"""Teacher ratings: portal rating and staff moderation / averages."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_permission,
    require_portal_user,
)
from app.core.pagination import Page, PageParams, page_params
from app.modules.teacher_ratings import service
from app.modules.teacher_ratings.models import TeacherRatingStatus
from app.modules.teacher_ratings.schemas import (
    TeacherRatingCreate,
    TeacherRatingMine,
    TeacherRatingPortalList,
    TeacherRatingRead,
    TeacherRatingSummary,
)

router = APIRouter()
Params = Annotated[PageParams, Depends(page_params)]
PortalUser = Annotated[CurrentUser, Depends(require_portal_user())]
CanView = Annotated[CurrentUser, Depends(require_permission("teacher_rating", "view"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("teacher_rating", "edit"))]
CanDelete = Annotated[CurrentUser, Depends(require_permission("teacher_rating", "delete"))]

staff = APIRouter(prefix="/teacher-ratings", tags=["teacher-ratings"])


@staff.get("", response_model=Page[TeacherRatingRead], summary="Ratings of the academic year")
async def list_ratings(
    db: DbSession,
    _: CanView,
    params: Params,
    year: AcademicYearDep,
    staff_id: int | None = None,
    status: TeacherRatingStatus | None = None,
) -> Page[TeacherRatingRead]:
    return await service.list_ratings(db, params, year, staff_id, status)


@staff.get(
    "/summary",
    response_model=Page[TeacherRatingSummary],
    summary="Average approved rating per teacher",
)
async def summary(
    db: DbSession, _: CanView, params: Params, year: AcademicYearDep, staff_id: int | None = None
) -> Page[TeacherRatingSummary]:
    return await service.summary(db, params, year, staff_id)


@staff.post(
    "/{rating_id}/approve", response_model=TeacherRatingRead, summary="Approve (publish) a rating"
)
async def approve(db: DbSession, actor: CanEdit, rating_id: int) -> TeacherRatingRead:
    return await service.moderate(db, actor, rating_id, TeacherRatingStatus.APPROVED)


@staff.post("/{rating_id}/hide", response_model=TeacherRatingRead, summary="Hide a rating")
async def hide(db: DbSession, actor: CanEdit, rating_id: int) -> TeacherRatingRead:
    return await service.moderate(db, actor, rating_id, TeacherRatingStatus.HIDDEN)


@staff.delete("/{rating_id}", status_code=204, summary="Delete a rating")
async def delete(db: DbSession, actor: CanDelete, rating_id: int) -> None:
    await service.delete_rating(db, actor, rating_id)


portal = APIRouter(prefix="/portal/students/{student_id}", tags=["portal"])


@portal.get(
    "/teachers",
    response_model=TeacherRatingPortalList,
    summary="Teachers of the student (with my rating)",
)
async def portal_teachers(
    db: DbSession, current: PortalUser, student_id: int, year: AcademicYearDep
) -> TeacherRatingPortalList:
    return await service.portal_teachers(db, current, student_id, year)


@portal.post(
    "/teacher-ratings",
    response_model=TeacherRatingMine,
    status_code=201,
    summary="Rate a teacher (once per academic year)",
)
async def portal_rate(
    db: DbSession,
    current: PortalUser,
    student_id: int,
    year: AcademicYearDep,
    body: TeacherRatingCreate,
) -> TeacherRatingMine:
    return await service.portal_rate(db, current, student_id, year, body)


router.include_router(staff)
router.include_router(portal)
