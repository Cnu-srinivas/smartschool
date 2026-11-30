"""Lesson plan API: lessons, topics, syllabus status, plans, comments, copy, reports, portal.

Static paths are declared before their ``/{id}`` siblings.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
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
from app.modules.academics.schemas import StaffOption
from app.modules.homework.common import stream
from app.modules.lesson_plan import common, copy, entries, portal_service, reports, service
from app.modules.lesson_plan.schemas import (
    LessonCopyRequest,
    LessonCopyResult,
    LessonCopyYear,
    LessonCreate,
    LessonPlanCommentCreate,
    LessonPlanCommentRead,
    LessonPlanEntryCreate,
    LessonPlanEntryRead,
    LessonPlanEntryUpdate,
    LessonPlanPeriod,
    LessonPlanSubjectOption,
    LessonPlanUploadRead,
    LessonRead,
    LessonUpdate,
    PortalLessonPlanDetail,
    PortalLessonPlanEntry,
    SyllabusReport,
    SyllabusStatus,
    TeacherSyllabusReport,
    TopicCreate,
    TopicRead,
    TopicStatusUpdate,
    TopicUpdate,
)

router = APIRouter()
staff = APIRouter(prefix="/lesson-plan", tags=["lesson-plan"])
portal = APIRouter(prefix="/portal/students/{student_id}", tags=["portal", "lesson-plan"])

Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
Format = Annotated[Literal["json", "csv"], Query(alias="format")]
_BINARY: dict[int | str, dict[str, Any]] = {200: {"content": {"application/octet-stream": {}}}}
_CSV: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}


def _perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


def _any(*keys: str) -> Any:
    return Annotated[CurrentUser, Depends(require_any_permission(*keys))]


LessonView = _perm("lesson", "view")
LessonAdd = _perm("lesson", "add")
LessonEdit = _perm("lesson", "edit")
LessonDelete = _perm("lesson", "delete")
TopicView = _perm("topic", "view")
TopicAdd = _perm("topic", "add")
TopicEdit = _perm("topic", "edit")
TopicDelete = _perm("topic", "delete")
PlanView = _perm("lesson_plan", "view")
PlanAdd = _perm("lesson_plan", "add")
PlanEdit = _perm("lesson_plan", "edit")
PlanWrite = _any("lesson_plan:add", "lesson_plan:edit")
PlanAny = _any("lesson_plan:view", "lesson_plan:add", "lesson_plan:edit")
StatusView = _perm("syllabus_status", "view")
StatusEdit = _perm("syllabus_status", "edit")
CommentView = _perm("lesson_plan_comment", "view")
CommentAdd = _perm("lesson_plan_comment", "add")
CommentDelete = _perm("lesson_plan_comment", "delete")
CopyView = _perm("copy_old_lesson", "view")
CopyAdd = _perm("copy_old_lesson", "add")
SyllabusReportView = _perm("syllabus_status_report", "view")
TeacherReportView = _perm("teacher_syllabus_status_report", "view")
Lookup = _any(
    "lesson:view", "lesson:add", "topic:view", "lesson_plan:view", "lesson_plan:add",
    "lesson_plan:edit", "syllabus_status:view", "copy_old_lesson:view",
    "syllabus_status_report:view", "teacher_syllabus_status_report:view",
)  # fmt: skip
StaffLookup = _any(
    "lesson_plan:view", "lesson_plan:add", "lesson_plan:edit",
    "teacher_syllabus_status_report:view",
)  # fmt: skip
Portal = Annotated[CurrentUser, Depends(require_portal_user())]
OptId = Annotated[int | None, Query(ge=1)]


# =========================================================================================
# Lookups
# =========================================================================================


@staff.get(
    "/subject-options",
    response_model=list[LessonPlanSubjectOption],
    summary="Subjects taught in a class-section (its subject group for the year)",
)
async def subject_options(
    db: DbSession, _: Lookup, year: AcademicYearDep, class_section_id: Annotated[int, Query(ge=1)]
) -> list[LessonPlanSubjectOption]:
    return await service.subject_options(db, year.id, class_section_id)


@staff.get(
    "/staff-options", response_model=Page[StaffOption], summary="Teachers (active staff) picker"
)
async def staff_options(db: DbSession, _: StaffLookup, params: Params) -> Page[StaffOption]:
    return await service.staff_options(db, params)


@staff.get(
    "/periods",
    response_model=list[LessonPlanPeriod],
    summary="Timetable periods of a class-section or teacher (optionally of one date's weekday)",
)
async def periods(
    db: DbSession,
    _: PlanAny,
    year: AcademicYearDep,
    class_section_id: OptId = None,
    staff_id: OptId = None,
    on: Annotated[date | None, Query(alias="date")] = None,
) -> list[LessonPlanPeriod]:
    return await service.periods(
        db, year, class_section_id=class_section_id, staff_id=staff_id, on=on
    )


# =========================================================================================
# Lessons
# =========================================================================================


@staff.get("/lessons", response_model=Page[LessonRead], summary="List lessons (year-scoped)")
async def list_lessons(
    db: DbSession,
    _: LessonView,
    year: AcademicYearDep,
    params: Params,
    class_section_id: OptId = None,
    subject_id: OptId = None,
) -> Page[LessonRead]:
    return await service.list_lessons(
        db, year, params, class_section_id=class_section_id, subject_id=subject_id
    )


@staff.post(
    "/lessons",
    response_model=list[LessonRead],
    status_code=status.HTTP_201_CREATED,
    summary="Create one or more lessons for a class-section and subject",
)
async def create_lessons(
    db: DbSession, actor: LessonAdd, year: AcademicYearDep, body: LessonCreate
) -> list[LessonRead]:
    return await service.create_lessons(db, actor, year, body)


@staff.get("/lessons/{lesson_id}", response_model=LessonRead, summary="Get a lesson")
async def get_lesson(db: DbSession, _: LessonView, lesson_id: int) -> LessonRead:
    return (await service.lesson_reads(db, [await common.lesson_or_404(db, lesson_id)]))[0]


@staff.patch("/lessons/{lesson_id}", response_model=LessonRead, summary="Rename / reorder")
async def update_lesson(
    db: DbSession, actor: LessonEdit, lesson_id: int, body: LessonUpdate
) -> LessonRead:
    return await service.update_lesson(db, actor, lesson_id, body)


@staff.delete(
    "/lessons/{lesson_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a lesson without topics",
)
async def delete_lesson(db: DbSession, actor: LessonDelete, lesson_id: int) -> None:
    await service.delete_lesson(db, actor, lesson_id)


# =========================================================================================
# Topics and syllabus status
# =========================================================================================


@staff.get("/topics", response_model=Page[TopicRead], summary="List topics (year-scoped)")
async def list_topics(
    db: DbSession,
    _: TopicView,
    year: AcademicYearDep,
    params: Params,
    lesson_id: OptId = None,
    class_section_id: OptId = None,
    subject_id: OptId = None,
    completed: bool | None = None,
) -> Page[TopicRead]:
    return await service.list_topics(
        db,
        year,
        params,
        lesson_id=lesson_id,
        class_section_id=class_section_id,
        subject_id=subject_id,
        completed=completed,
    )


@staff.post(
    "/topics",
    response_model=list[TopicRead],
    status_code=status.HTTP_201_CREATED,
    summary="Create one or more topics in a lesson",
)
async def create_topics(db: DbSession, actor: TopicAdd, body: TopicCreate) -> list[TopicRead]:
    return await service.create_topics(db, actor, body)


@staff.get("/topics/{topic_id}", response_model=TopicRead, summary="Get a topic")
async def get_topic(db: DbSession, _: TopicView, topic_id: int) -> TopicRead:
    return service.topic_read(await common.topic_or_404(db, topic_id))


@staff.patch("/topics/{topic_id}", response_model=TopicRead, summary="Rename / reorder")
async def update_topic(
    db: DbSession, actor: TopicEdit, topic_id: int, body: TopicUpdate
) -> TopicRead:
    return await service.update_topic(db, actor, topic_id, body)


@staff.delete(
    "/topics/{topic_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a topic without lesson plans",
)
async def delete_topic(db: DbSession, actor: TopicDelete, topic_id: int) -> None:
    await service.delete_topic(db, actor, topic_id)


@staff.put(
    "/topics/{topic_id}/status",
    response_model=TopicRead,
    summary="Mark a topic completed (with its date) or pending (syllabus status)",
)
async def set_topic_status(
    db: DbSession, actor: StatusEdit, topic_id: int, body: TopicStatusUpdate
) -> TopicRead:
    return await service.set_topic_status(db, actor, topic_id, body)


@staff.get(
    "/syllabus-status",
    response_model=SyllabusStatus,
    summary="Lessons and topics with completion for a class-section",
)
async def syllabus_status(
    db: DbSession,
    _: StatusView,
    year: AcademicYearDep,
    class_section_id: Annotated[int, Query(ge=1)],
    subject_id: OptId = None,
) -> SyllabusStatus:
    return await service.syllabus_status(db, year, class_section_id, subject_id)


# =========================================================================================
# Lesson plan entries
# =========================================================================================


@staff.post(
    "/entries/attachments",
    response_model=LessonPlanUploadRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a lesson plan attachment (validated); then pass its file_id",
)
async def upload_attachment(
    db: DbSession, actor: PlanWrite, storage: StorageDep, file: Annotated[UploadFile, File()]
) -> LessonPlanUploadRead:
    return await entries.upload_attachment(db, storage, actor, file)


@staff.get(
    "/entries", response_model=Page[LessonPlanEntryRead], summary="List lesson plans (year-scoped)"
)
async def list_entries(
    db: DbSession,
    _: PlanView,
    year: AcademicYearDep,
    params: Params,
    class_section_id: OptId = None,
    subject_id: OptId = None,
    staff_id: OptId = None,
    lesson_id: OptId = None,
    topic_id: OptId = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[LessonPlanEntryRead]:
    return await entries.list_entries(
        db,
        year,
        params,
        class_section_id=class_section_id,
        subject_id=subject_id,
        staff_id=staff_id,
        lesson_id=lesson_id,
        topic_id=topic_id,
        date_from=date_from,
        date_to=date_to,
    )


@staff.post(
    "/entries",
    response_model=LessonPlanEntryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Plan a topic on a date / timetable period",
)
async def create_entry(
    db: DbSession, actor: PlanAdd, body: LessonPlanEntryCreate
) -> LessonPlanEntryRead:
    return await entries.create_entry(db, actor, body)


@staff.get("/entries/{entry_id}", response_model=LessonPlanEntryRead, summary="Get a plan")
async def get_entry(db: DbSession, _: PlanView, entry_id: int) -> LessonPlanEntryRead:
    return await entries.read_entry(db, entry_id)


@staff.patch("/entries/{entry_id}", response_model=LessonPlanEntryRead, summary="Update a plan")
async def update_entry(
    db: DbSession, actor: PlanEdit, entry_id: int, body: LessonPlanEntryUpdate
) -> LessonPlanEntryRead:
    return await entries.update_entry(db, actor, entry_id, body)


@staff.delete(
    "/entries/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a plan (lesson_plan:edit; refused while it has comments)",
)
async def delete_entry(db: DbSession, actor: PlanEdit, entry_id: int) -> None:
    await entries.delete_entry(db, actor, entry_id)


@staff.get(
    "/entries/{entry_id}/attachments/{file_id}",
    response_class=Response,
    responses=_BINARY,
    summary="Download a lesson plan attachment",
)
async def download_attachment(
    db: DbSession, _: PlanView, storage: StorageDep, entry_id: int, file_id: int
) -> Response:
    entry = await common.entry_or_404(db, entry_id)
    return await stream(storage, entries.attachment_of(entry, file_id))


@staff.get(
    "/entries/{entry_id}/comments",
    response_model=Page[LessonPlanCommentRead],
    summary="Comments on a lesson plan (oldest first)",
)
async def list_comments(
    db: DbSession, actor: CommentView, entry_id: int, params: Params
) -> Page[LessonPlanCommentRead]:
    return await entries.list_comments(db, actor, entry_id, params)


@staff.post(
    "/entries/{entry_id}/comments",
    response_model=LessonPlanCommentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Comment on a lesson plan",
)
async def add_comment(
    db: DbSession, actor: CommentAdd, entry_id: int, body: LessonPlanCommentCreate
) -> LessonPlanCommentRead:
    entry = await common.entry_or_404(db, entry_id)
    return await entries.add_comment(db, actor, entry, body)


@staff.delete(
    "/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a comment",
)
async def delete_comment(db: DbSession, actor: CommentDelete, comment_id: int) -> None:
    await entries.delete_comment(db, actor, comment_id)


# =========================================================================================
# Copy old lessons
# =========================================================================================


@staff.get(
    "/copy/years",
    response_model=list[LessonCopyYear],
    summary="Academic years to copy lessons from",
)
async def copy_years(db: DbSession, _: CopyView) -> list[LessonCopyYear]:
    return await copy.years(db)


@staff.post(
    "/copy/preview",
    response_model=LessonCopyResult,
    summary="Preview copying lessons/topics into the selected year (no changes)",
)
async def copy_preview(
    db: DbSession, _: CopyView, year: AcademicYearDep, body: LessonCopyRequest
) -> LessonCopyResult:
    return await copy.preview(db, year, body)


@staff.post(
    "/copy",
    response_model=LessonCopyResult,
    summary="Copy lessons/topics into the selected year (idempotent)",
)
async def copy_apply(
    db: DbSession, actor: CopyAdd, year: AcademicYearDep, body: LessonCopyRequest
) -> LessonCopyResult:
    return await copy.apply(db, actor, year, body)


# =========================================================================================
# Reports
# =========================================================================================


@staff.get(
    "/reports/syllabus-status",
    response_model=SyllabusReport,
    responses=_CSV,
    summary="Syllabus status report of a class-section (CSV: per subject, or per topic)",
)
async def syllabus_report(
    db: DbSession,
    _: SyllabusReportView,
    year: AcademicYearDep,
    class_section_id: Annotated[int, Query(ge=1)],
    subject_id: OptId = None,
    detail: Literal["subjects", "topics"] = "subjects",
    fmt: Format = "json",
) -> Any:
    report = await reports.syllabus_report(db, year, class_section_id, subject_id)
    if fmt == "csv":
        topics = detail == "topics"
        return common.csv_response(
            "syllabus-status-topics" if topics else "syllabus-status",
            reports.SYLLABUS_TOPIC_HEADERS if topics else reports.SYLLABUS_HEADERS,
            reports.syllabus_csv_rows(report, topics=topics),
        )
    return report


@staff.get(
    "/reports/teacher-syllabus-status",
    response_model=TeacherSyllabusReport,
    responses=_CSV,
    summary="Teacher syllabus status: plans and completion per teacher, class and subject",
)
async def teacher_report(
    db: DbSession,
    _: TeacherReportView,
    year: AcademicYearDep,
    class_section_id: OptId = None,
    subject_id: OptId = None,
    staff_id: OptId = None,
    date_from: date | None = None,
    date_to: date | None = None,
    fmt: Format = "json",
) -> Any:
    report = await reports.teacher_report(
        db,
        year,
        class_section_id=class_section_id,
        subject_id=subject_id,
        staff_id=staff_id,
        date_from=date_from,
        date_to=date_to,
    )
    if fmt == "csv":
        return common.csv_response(
            "teacher-syllabus-status", reports.TEACHER_HEADERS, reports.teacher_csv_rows(report)
        )
    return report


# =========================================================================================
# Portal
# =========================================================================================


@portal.get(
    "/lesson-plan",
    response_model=Page[PortalLessonPlanEntry],
    summary="Lesson plans of the student's class-section (default: this week)",
)
async def portal_list(
    db: DbSession,
    current: Portal,
    year: AcademicYearDep,
    student_id: int,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    subject_id: OptId = None,
) -> Page[PortalLessonPlanEntry]:
    return await portal_service.list_plans(
        db,
        current,
        student_id,
        year,
        params,
        date_from=date_from,
        date_to=date_to,
        subject_id=subject_id,
    )


@portal.get(
    "/lesson-plan/{entry_id}",
    response_model=PortalLessonPlanDetail,
    summary="Lesson plan detail with comments",
)
async def portal_detail(
    db: DbSession, current: Portal, student_id: int, entry_id: int
) -> PortalLessonPlanDetail:
    return await portal_service.read_plan(db, current, student_id, entry_id)


@portal.get(
    "/lesson-plan/{entry_id}/attachments/{file_id}",
    response_class=Response,
    responses=_BINARY,
    summary="Download a lesson plan attachment",
)
async def portal_attachment(
    db: DbSession,
    current: Portal,
    storage: StorageDep,
    student_id: int,
    entry_id: int,
    file_id: int,
) -> Response:
    stored = await portal_service.attachment(db, current, student_id, entry_id, file_id)
    return await stream(storage, stored)


@portal.post(
    "/lesson-plan/{entry_id}/comments",
    response_model=LessonPlanCommentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Comment on a lesson plan",
)
async def portal_comment(
    db: DbSession,
    current: Portal,
    student_id: int,
    entry_id: int,
    body: LessonPlanCommentCreate,
) -> LessonPlanCommentRead:
    return await portal_service.add_comment(db, current, student_id, entry_id, body)


@portal.delete(
    "/lesson-plan/{entry_id}/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete one of your own comments",
)
async def portal_delete_comment(
    db: DbSession, current: Portal, student_id: int, entry_id: int, comment_id: int
) -> None:
    await portal_service.delete_comment(db, current, student_id, entry_id, comment_id)


@portal.get(
    "/syllabus-status",
    response_model=SyllabusStatus | None,
    summary="Syllabus completion of the student's class-section (null when not enrolled)",
)
async def portal_syllabus(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int
) -> SyllabusStatus | None:
    return await portal_service.syllabus(db, current, student_id, year)


router.include_router(staff)
router.include_router(portal)
