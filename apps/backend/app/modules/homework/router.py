"""Homework API: staff homework + evaluation, daily assignments, reports, portal.

Static paths (``/homework/subject-options``, ``/homework/attachments``,
``/homework/reports/...``) are declared before ``/homework/{homework_id}``.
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
from app.modules.academics import service as academics_service
from app.modules.academics.schemas import StaffOption
from app.modules.homework import common, daily_service, portal_service, reports, service
from app.modules.homework.models import DailyAssignmentStatus
from app.modules.homework.schemas import (
    DailyAssignmentEvaluate,
    DailyAssignmentRead,
    HomeworkCreate,
    HomeworkEvaluationReport,
    HomeworkEvaluationResult,
    HomeworkEvaluationSave,
    HomeworkRead,
    HomeworkRosterRow,
    HomeworkState,
    HomeworkStudentReport,
    HomeworkSubjectOption,
    HomeworkUpdate,
    HomeworkUploadRead,
    PortalDailyAssignmentCreate,
    PortalDailyAssignmentUpdate,
    PortalHomeworkRead,
    PortalSubmissionSave,
    StudentHomeworkState,
)
from app.workers.queue import JobQueue, get_queue

router = APIRouter()
staff = APIRouter(tags=["homework"])
portal = APIRouter(prefix="/portal/students/{student_id}", tags=["portal", "homework"])

Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
Queue = Annotated[JobQueue, Depends(get_queue)]
Format = Annotated[Literal["json", "csv"], Query(alias="format")]
_BINARY: dict[int | str, dict[str, Any]] = {200: {"content": {"application/octet-stream": {}}}}
_CSV: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}

CanView = Annotated[CurrentUser, Depends(require_permission("homework", "view"))]
CanAdd = Annotated[CurrentUser, Depends(require_permission("homework", "add"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("homework", "edit"))]
CanDelete = Annotated[CurrentUser, Depends(require_permission("homework", "delete"))]
CanUpload = Annotated[CurrentUser, Depends(require_any_permission("homework:add", "homework:edit"))]
CanSeeWork = Annotated[
    CurrentUser, Depends(require_any_permission("homework:view", "homework_evaluation:view"))
]
CanEvaluate = Annotated[CurrentUser, Depends(require_permission("homework_evaluation", "add"))]
CanLookup = Annotated[
    CurrentUser,
    Depends(
        require_any_permission(
            "homework:view",
            "homework:add",
            "homework:edit",
            "daily_assignment:view",
            "homework_evaluation_report:view",
        )
    ),
]
CanReport = Annotated[
    CurrentUser, Depends(require_permission("homework_evaluation_report", "view"))
]
DailyView = Annotated[CurrentUser, Depends(require_permission("daily_assignment", "view"))]
DailyEdit = Annotated[CurrentUser, Depends(require_permission("daily_assignment", "edit"))]
Portal = Annotated[CurrentUser, Depends(require_portal_user())]


# =========================================================================================
# Staff: lookups, uploads, reports
# =========================================================================================


@staff.get(
    "/homework/subject-options",
    response_model=list[HomeworkSubjectOption],
    summary="Subjects taught in a class-section (its subject group for the year)",
)
async def subject_options(
    db: DbSession,
    _: CanLookup,
    year: AcademicYearDep,
    class_section_id: Annotated[int, Query(ge=1)],
) -> list[HomeworkSubjectOption]:
    return await common.subject_options(db, year.id, class_section_id)


@staff.get(
    "/homework/staff-options",
    response_model=Page[StaffOption],
    summary="Teachers (active staff) picker for homework",
)
async def staff_options(db: DbSession, _: CanLookup, params: Params) -> Page[StaffOption]:
    return await academics_service.list_staff_options(db, params, include_inactive=False)


@staff.post(
    "/homework/attachments",
    response_model=HomeworkUploadRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a homework attachment (validated); then pass its file_id",
)
async def upload_attachment(
    db: DbSession, actor: CanUpload, storage: StorageDep, file: Annotated[UploadFile, File()]
) -> HomeworkUploadRead:
    return await service.upload_attachment(db, storage, actor, file)


@staff.get(
    "/homework/reports/evaluation",
    response_model=HomeworkEvaluationReport,
    responses=_CSV,
    summary="Homework evaluation report (submitted / late / pending / evaluated per homework)",
)
async def evaluation_report(
    db: DbSession,
    _: CanReport,
    year: AcademicYearDep,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    subject_id: Annotated[int | None, Query(ge=1)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    fmt: Format = "json",
) -> Any:
    report = await reports.evaluation_report(
        db,
        year,
        class_section_id=class_section_id,
        subject_id=subject_id,
        date_from=date_from,
        date_to=date_to,
    )
    if fmt == "csv":
        return common.csv_response(
            "homework-evaluation-report", reports.SUMMARY_HEADERS, reports.summary_csv_rows(report)
        )
    return report


@staff.get(
    "/homework/reports/evaluation/{homework_id}",
    response_model=HomeworkStudentReport,
    responses=_CSV,
    summary="Per-student evaluation report of one homework",
)
async def student_report(
    db: DbSession, _: CanReport, homework_id: int, fmt: Format = "json"
) -> Any:
    report = await reports.student_report(db, homework_id)
    if fmt == "csv":
        return common.csv_response(
            f"homework-{homework_id}-evaluation",
            reports.STUDENT_HEADERS,
            reports.student_csv_rows(report),
        )
    return report


# =========================================================================================
# Staff: homework
# =========================================================================================


@staff.get("/homework", response_model=Page[HomeworkRead], summary="List homework (year-scoped)")
async def list_homework(
    db: DbSession,
    _: CanView,
    year: AcademicYearDep,
    params: Params,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    subject_id: Annotated[int | None, Query(ge=1)] = None,
    staff_id: Annotated[int | None, Query(ge=1)] = None,
    state: HomeworkState | None = None,
) -> Page[HomeworkRead]:
    return await service.list_homework(
        db,
        year,
        params,
        class_section_id=class_section_id,
        subject_id=subject_id,
        staff_id=staff_id,
        state=state,
    )


@staff.post(
    "/homework",
    response_model=HomeworkRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create homework (notifies the class: homework_assigned)",
)
async def create_homework(
    db: DbSession, actor: CanAdd, year: AcademicYearDep, queue: Queue, body: HomeworkCreate
) -> HomeworkRead:
    return await service.create_homework(db, actor, year, body, queue)


@staff.get("/homework/{homework_id}", response_model=HomeworkRead, summary="Get homework")
async def get_homework(db: DbSession, _: CanSeeWork, homework_id: int) -> HomeworkRead:
    return await service.read_homework(db, homework_id)


@staff.patch("/homework/{homework_id}", response_model=HomeworkRead, summary="Update homework")
async def update_homework(
    db: DbSession, actor: CanEdit, homework_id: int, body: HomeworkUpdate
) -> HomeworkRead:
    return await service.update_homework(db, actor, homework_id, body)


@staff.delete(
    "/homework/{homework_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete homework (refused once students handed in)",
)
async def delete_homework(db: DbSession, actor: CanDelete, homework_id: int) -> None:
    await service.delete_homework(db, actor, homework_id)


@staff.get(
    "/homework/{homework_id}/attachments/{file_id}",
    response_class=Response,
    responses=_BINARY,
    summary="Download a homework attachment",
)
async def download_attachment(
    db: DbSession, _: CanSeeWork, storage: StorageDep, homework_id: int, file_id: int
) -> Response:
    return await common.stream(storage, await service.attachment_file(db, homework_id, file_id))


@staff.get(
    "/homework/{homework_id}/submissions",
    response_model=Page[HomeworkRosterRow],
    summary="Class roster with each student's submission and evaluation",
)
async def list_submissions(
    db: DbSession,
    _: CanSeeWork,
    homework_id: int,
    params: Params,
    state: StudentHomeworkState | None = None,
) -> Page[HomeworkRosterRow]:
    return await service.list_roster(db, homework_id, params, state)


@staff.get(
    "/homework/{homework_id}/submissions/{submission_id}/files/{file_id}",
    response_class=Response,
    responses=_BINARY,
    summary="Download a file of a student's submission",
)
async def download_submission_file(
    db: DbSession,
    _: CanSeeWork,
    storage: StorageDep,
    homework_id: int,
    submission_id: int,
    file_id: int,
) -> Response:
    stored = await service.submission_file(db, homework_id, submission_id, file_id)
    return await common.stream(storage, stored)


@staff.put(
    "/homework/{homework_id}/evaluations",
    response_model=HomeworkEvaluationResult,
    summary="Save evaluations (marks / grade / remarks / status) for students",
)
async def save_evaluations(
    db: DbSession, actor: CanEvaluate, homework_id: int, body: HomeworkEvaluationSave
) -> HomeworkEvaluationResult:
    return await service.save_evaluations(db, actor, homework_id, body)


# =========================================================================================
# Staff: daily assignments
# =========================================================================================


@staff.get(
    "/daily-assignments",
    response_model=Page[DailyAssignmentRead],
    summary="List students' daily assignments (year-scoped)",
)
async def list_daily(
    db: DbSession,
    _: DailyView,
    year: AcademicYearDep,
    params: Params,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    subject_id: Annotated[int | None, Query(ge=1)] = None,
    student_id: Annotated[int | None, Query(ge=1)] = None,
    status_: Annotated[DailyAssignmentStatus | None, Query(alias="status")] = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[DailyAssignmentRead]:
    return await daily_service.list_daily(
        db,
        year,
        params,
        class_section_id=class_section_id,
        subject_id=subject_id,
        student_id=student_id,
        status=status_,
        date_from=date_from,
        date_to=date_to,
    )


@staff.get(
    "/daily-assignments/{daily_id}",
    response_model=DailyAssignmentRead,
    summary="Get a daily assignment",
)
async def get_daily(db: DbSession, _: DailyView, daily_id: int) -> DailyAssignmentRead:
    return await daily_service.read_daily(db, daily_id)


@staff.put(
    "/daily-assignments/{daily_id}/evaluation",
    response_model=DailyAssignmentRead,
    summary="Evaluate a daily assignment (remark)",
)
async def evaluate_daily(
    db: DbSession, actor: DailyEdit, daily_id: int, body: DailyAssignmentEvaluate
) -> DailyAssignmentRead:
    return await daily_service.evaluate(db, actor, daily_id, body)


@staff.get(
    "/daily-assignments/{daily_id}/attachment",
    response_class=Response,
    responses=_BINARY,
    summary="Download the attachment of a daily assignment",
)
async def download_daily_attachment(
    db: DbSession, _: DailyView, storage: StorageDep, daily_id: int
) -> Response:
    row = await daily_service.get_or_404(db, daily_id)
    return await common.stream(storage, daily_service.attachment_of(row))


# =========================================================================================
# Portal (students and parents; ownership checked in the services)
# =========================================================================================


@portal.get(
    "/homework",
    response_model=Page[PortalHomeworkRead],
    summary="Homework of the student's class-section with the student's status",
)
async def portal_list_homework(
    db: DbSession,
    current: Portal,
    year: AcademicYearDep,
    student_id: int,
    params: Params,
    state: portal_service.PortalState | None = None,
    subject_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[PortalHomeworkRead]:
    return await portal_service.list_homework(
        db, current, student_id, year, params, state=state, subject_id=subject_id
    )


@portal.get(
    "/homework/{homework_id}",
    response_model=PortalHomeworkRead,
    summary="Homework detail with the student's submission and evaluation",
)
async def portal_get_homework(
    db: DbSession, current: Portal, student_id: int, homework_id: int
) -> PortalHomeworkRead:
    return await portal_service.read_homework(db, current, student_id, homework_id)


@portal.put(
    "/homework/{homework_id}/submission",
    response_model=PortalHomeworkRead,
    summary="Hand in (or replace) the submission: text + files from POST /portal/uploads",
)
async def portal_submit(
    db: DbSession,
    current: Portal,
    student_id: int,
    homework_id: int,
    body: PortalSubmissionSave,
) -> PortalHomeworkRead:
    return await portal_service.submit(db, current, student_id, homework_id, body)


@portal.get(
    "/homework/{homework_id}/attachments/{file_id}",
    response_class=Response,
    responses=_BINARY,
    summary="Download a homework attachment",
)
async def portal_download_attachment(
    db: DbSession,
    current: Portal,
    storage: StorageDep,
    student_id: int,
    homework_id: int,
    file_id: int,
) -> Response:
    stored = await portal_service.attachment_file(db, current, student_id, homework_id, file_id)
    return await common.stream(storage, stored)


@portal.get(
    "/homework/{homework_id}/submission/files/{file_id}",
    response_class=Response,
    responses=_BINARY,
    summary="Download a file of the student's own submission",
)
async def portal_download_submission_file(
    db: DbSession,
    current: Portal,
    storage: StorageDep,
    student_id: int,
    homework_id: int,
    file_id: int,
) -> Response:
    stored = await portal_service.submission_file(db, current, student_id, homework_id, file_id)
    return await common.stream(storage, stored)


@portal.get(
    "/homework-subjects",
    response_model=list[HomeworkSubjectOption],
    summary="Subjects of the student's class-section (daily assignment form)",
)
async def portal_subjects(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int
) -> list[HomeworkSubjectOption]:
    return await daily_service.portal_subjects(db, current, student_id, year)


@portal.get(
    "/daily-assignments",
    response_model=Page[DailyAssignmentRead],
    summary="The student's daily assignments",
)
async def portal_list_daily(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int, params: Params
) -> Page[DailyAssignmentRead]:
    return await daily_service.portal_list(db, current, student_id, year, params)


@portal.post(
    "/daily-assignments",
    response_model=DailyAssignmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a daily assignment",
)
async def portal_create_daily(
    db: DbSession,
    current: Portal,
    year: AcademicYearDep,
    student_id: int,
    body: PortalDailyAssignmentCreate,
) -> DailyAssignmentRead:
    return await daily_service.portal_create(db, current, student_id, year, body)


@portal.patch(
    "/daily-assignments/{daily_id}",
    response_model=DailyAssignmentRead,
    summary="Edit a daily assignment (until it is evaluated)",
)
async def portal_update_daily(
    db: DbSession,
    current: Portal,
    student_id: int,
    daily_id: int,
    body: PortalDailyAssignmentUpdate,
) -> DailyAssignmentRead:
    return await daily_service.portal_update(db, current, student_id, daily_id, body)


@portal.delete(
    "/daily-assignments/{daily_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a daily assignment (until it is evaluated)",
)
async def portal_delete_daily(
    db: DbSession, current: Portal, student_id: int, daily_id: int
) -> None:
    await daily_service.portal_delete(db, current, student_id, daily_id)


@portal.get(
    "/daily-assignments/{daily_id}/attachment",
    response_class=Response,
    responses=_BINARY,
    summary="Download the attachment of a daily assignment",
)
async def portal_daily_attachment(
    db: DbSession, current: Portal, storage: StorageDep, student_id: int, daily_id: int
) -> Response:
    stored = await daily_service.portal_attachment(db, current, student_id, daily_id)
    return await common.stream(storage, stored)


router.include_router(staff)
router.include_router(portal)
