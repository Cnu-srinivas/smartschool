"""Staff endpoints: question bank, exams, questions-in-exam, students, attempts, evaluation,
results and the online-exam reports."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import Response

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
)
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.online_exams import (
    attempt_service,
    exam_service,
    question_service,
    results_service,
)
from app.modules.online_exams.models import (
    OnlineAttemptStatus,
    OnlineQuestionLevel,
    OnlineQuestionType,
)
from app.modules.online_exams.question_service import IMPORT_MAX_BYTES
from app.modules.online_exams.schemas import (
    OnlineAttemptDetail,
    OnlineAttemptRead,
    OnlineAttemptsReport,
    OnlineEvaluationInput,
    OnlineExamAssignResult,
    OnlineExamCreate,
    OnlineExamFileRef,
    OnlineExamItemRead,
    OnlineExamItemsAdd,
    OnlineExamItemUpdate,
    OnlineExamLookup,
    OnlineExamLookups,
    OnlineExamRead,
    OnlineExamResults,
    OnlineExamsReport,
    OnlineExamStatus,
    OnlineExamStudentRead,
    OnlineExamStudentsAssign,
    OnlineExamUpdate,
    OnlineQuestionCreate,
    OnlineQuestionImportReport,
    OnlineQuestionRead,
    OnlineQuestionUpdate,
)
from app.workers.queue import JobQueue, get_queue

router = APIRouter(tags=["online-exams"])
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
Format = Annotated[Literal["json", "csv"], Query()]
NO_CONTENT = status.HTTP_204_NO_CONTENT


def _a(resource: str, action: str) -> type[CurrentUser]:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]  # type: ignore[return-value]


def _any(*keys: str) -> type[CurrentUser]:
    return Annotated[CurrentUser, Depends(require_any_permission(*keys))]  # type: ignore[return-value]


QuestionV, QuestionA, QuestionE, QuestionD = (
    _a("question_bank", a) for a in ("view", "add", "edit", "delete")
)
ImportV, ImportA = _a("question_import", "view"), _a("question_import", "add")
ExamV, ExamA, ExamE, ExamD = (_a("online_exam", a) for a in ("view", "add", "edit", "delete"))
ItemV, ItemE = _a("online_exam_question", "view"), _a("online_exam_question", "edit")
StudentV, StudentE = _a("online_exam_student", "view"), _a("online_exam_student", "edit")
QuestionPicker = _any(
    "question_bank:view", "online_exam_question:view", "online_exam_question:edit"
)
ImageUpload = _any("question_bank:add", "question_bank:edit")
LookupUser = _any(
    "question_bank:view", "question_import:view", "online_exam:view", "online_exam_question:view"
)
AttemptV = _any("online_exam:view", "online_exam_student:view")
ExamAnyV = _any("online_exam:view", "online_exam_question:view", "online_exam_student:view")
ExamWiseV = _a("online_exam_wise_report", "view")
ExamsReportV = _a("online_exams_report", "view")
AttemptReportV = _a("online_exams_attempt_report", "view")
RankReportV = _a("online_exams_rank_report", "view")


def csv_response(content: str, filename: str) -> Response:
    return Response(
        content=content.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- Lookups & uploads --------------------------------------------------------------------------

ExamPicker = _any(
    "online_exam:view",
    "online_exam_wise_report:view",
    "online_exams_report:view",
    "online_exams_attempt_report:view",
    "online_exams_rank_report:view",
)


@router.get(
    "/online-exam-lookups/exams",
    response_model=list[OnlineExamLookup],
    summary="Exams of the academic year (pickers for results and reports)",
)
async def exam_options(
    db: DbSession, _: ExamPicker, year: AcademicYearDep
) -> list[OnlineExamLookup]:
    return await exam_service.exam_options(db, year)


@router.get(
    "/online-exam-lookups",
    response_model=OnlineExamLookups,
    summary="Subjects and classes for the question bank filters and forms",
)
async def lookups(db: DbSession, _: LookupUser) -> OnlineExamLookups:
    return await question_service.lookups(db)


@router.post(
    "/online-exam-uploads",
    response_model=OnlineExamFileRef,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a question image (validated image; referenced by image_file_id)",
)
async def upload_image(
    db: DbSession, actor: ImageUpload, storage: StorageDep, file: Annotated[UploadFile, File()]
) -> OnlineExamFileRef:
    return await question_service.upload_question_image(db, storage, actor, file)


# --- Question bank ------------------------------------------------------------------------------


@router.get(
    "/online-exam-questions",
    response_model=Page[OnlineQuestionRead],
    summary="List the question bank (filter by subject, class, type, level)",
)
async def list_questions(
    db: DbSession,
    _: QuestionPicker,
    params: Params,
    subject_id: Annotated[int | None, Query(ge=1)] = None,
    class_id: Annotated[int | None, Query(ge=1)] = None,
    question_type: Annotated[OnlineQuestionType | None, Query()] = None,
    level: Annotated[OnlineQuestionLevel | None, Query()] = None,
    exclude_exam_id: Annotated[
        int | None, Query(ge=1, description="Hide questions already in this exam")
    ] = None,
) -> Page[OnlineQuestionRead]:
    return await question_service.list_questions(
        db,
        params,
        subject_id=subject_id,
        class_id=class_id,
        question_type=question_type,
        level=level,
        exclude_exam_id=exclude_exam_id,
    )


@router.post(
    "/online-exam-questions",
    response_model=OnlineQuestionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a question",
)
async def create_question(
    db: DbSession, actor: QuestionA, body: OnlineQuestionCreate
) -> OnlineQuestionRead:
    return await question_service.create_question(db, actor, body)


@router.get(
    "/online-exam-questions/import-template",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
    summary="CSV template for the question import",
)
async def import_template(_: ImportV) -> Response:
    return csv_response(question_service.import_template_csv(), "online-exam-questions.csv")


@router.post(
    "/online-exam-questions/import",
    response_model=OnlineQuestionImportReport,
    summary="Import questions from CSV (all-or-nothing, per-line validation report)",
)
async def import_questions(
    db: DbSession,
    actor: ImportA,
    file: Annotated[UploadFile, File()],
    subject_id: Annotated[int, Form(ge=1)],
    class_id: Annotated[int | None, Form(ge=1)] = None,
    dry_run: Annotated[bool, Form()] = False,
) -> OnlineQuestionImportReport:
    content = await file.read(IMPORT_MAX_BYTES + 1)
    return await question_service.import_questions(
        db, actor, content, subject_id=subject_id, class_id=class_id, dry_run=dry_run
    )


@router.get(
    "/online-exam-questions/{question_id}",
    response_model=OnlineQuestionRead,
    summary="Get a question (with the correct answers)",
)
async def get_question(db: DbSession, _: QuestionPicker, question_id: int) -> OnlineQuestionRead:
    return await question_service.read_question(db, question_id)


@router.patch(
    "/online-exam-questions/{question_id}",
    response_model=OnlineQuestionRead,
    summary="Edit a question (type/options are frozen once used in an attempted exam)",
)
async def update_question(
    db: DbSession, actor: QuestionE, question_id: int, body: OnlineQuestionUpdate
) -> OnlineQuestionRead:
    return await question_service.update_question(db, actor, question_id, body)


@router.delete(
    "/online-exam-questions/{question_id}",
    status_code=NO_CONTENT,
    summary="Delete a question that no exam uses",
)
async def delete_question(db: DbSession, actor: QuestionD, question_id: int) -> None:
    await question_service.delete_question(db, actor, question_id)


# --- Exams --------------------------------------------------------------------------------------


@router.get("/online-exams", response_model=Page[OnlineExamRead], summary="List online exams")
async def list_exams(
    db: DbSession,
    _: ExamV,
    year: AcademicYearDep,
    params: Params,
    status_filter: Annotated[OnlineExamStatus | None, Query(alias="status")] = None,
) -> Page[OnlineExamRead]:
    return await exam_service.list_exams(db, year, params, status_filter)


@router.post(
    "/online-exams",
    response_model=OnlineExamRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an online exam (draft) in the academic year",
)
async def create_exam(
    db: DbSession, actor: ExamA, year: AcademicYearDep, body: OnlineExamCreate
) -> OnlineExamRead:
    return await exam_service.create_exam(db, actor, year, body)


@router.get("/online-exams/{exam_id}", response_model=OnlineExamRead, summary="Get an exam")
async def get_exam(db: DbSession, _: ExamAnyV, exam_id: int) -> OnlineExamRead:
    return await exam_service.get_exam(db, exam_id)


@router.patch("/online-exams/{exam_id}", response_model=OnlineExamRead, summary="Edit an exam")
async def update_exam(
    db: DbSession, actor: ExamE, exam_id: int, body: OnlineExamUpdate
) -> OnlineExamRead:
    return await exam_service.update_exam(db, actor, exam_id, body)


@router.delete(
    "/online-exams/{exam_id}",
    status_code=NO_CONTENT,
    summary="Delete an exam nobody has attempted",
)
async def delete_exam(db: DbSession, actor: ExamD, exam_id: int) -> None:
    await exam_service.delete_exam(db, actor, exam_id)


@router.post(
    "/online-exams/{exam_id}/publish",
    response_model=OnlineExamRead,
    summary="Publish the exam to its assigned students",
)
async def publish_exam(db: DbSession, actor: ExamE, exam_id: int) -> OnlineExamRead:
    return await exam_service.set_published(db, actor, exam_id, True)


@router.post(
    "/online-exams/{exam_id}/unpublish",
    response_model=OnlineExamRead,
    summary="Withdraw an exam nobody has attempted",
)
async def unpublish_exam(db: DbSession, actor: ExamE, exam_id: int) -> OnlineExamRead:
    return await exam_service.set_published(db, actor, exam_id, False)


# --- Questions in an exam -----------------------------------------------------------------------


@router.get(
    "/online-exams/{exam_id}/items",
    response_model=list[OnlineExamItemRead],
    summary="Questions in the exam with their marks",
)
async def list_items(db: DbSession, _: ItemV, exam_id: int) -> list[OnlineExamItemRead]:
    return await exam_service.list_items(db, exam_id)


@router.post(
    "/online-exams/{exam_id}/items",
    response_model=list[OnlineExamItemRead],
    summary="Add bank questions to the exam (marks and negative marks per question)",
)
async def add_items(
    db: DbSession, actor: ItemE, exam_id: int, body: OnlineExamItemsAdd
) -> list[OnlineExamItemRead]:
    return await exam_service.add_items(db, actor, exam_id, body)


@router.patch(
    "/online-exams/{exam_id}/items/{item_id}",
    response_model=list[OnlineExamItemRead],
    summary="Change a question's marks or position",
)
async def update_item(
    db: DbSession, actor: ItemE, exam_id: int, item_id: int, body: OnlineExamItemUpdate
) -> list[OnlineExamItemRead]:
    return await exam_service.update_item(db, actor, exam_id, item_id, body)


@router.delete(
    "/online-exams/{exam_id}/items/{item_id}",
    status_code=NO_CONTENT,
    summary="Remove a question from the exam",
)
async def remove_item(db: DbSession, actor: ItemE, exam_id: int, item_id: int) -> None:
    await exam_service.remove_item(db, actor, exam_id, item_id)


# --- Students -----------------------------------------------------------------------------------


@router.get(
    "/online-exams/{exam_id}/students",
    response_model=Page[OnlineExamStudentRead],
    summary="Assigned students with their attempt status",
)
async def list_students(
    db: DbSession,
    _: StudentV,
    exam_id: int,
    params: Params,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[OnlineExamStudentRead]:
    return await exam_service.list_students(db, exam_id, params, class_section_id)


@router.post(
    "/online-exams/{exam_id}/students",
    response_model=OnlineExamAssignResult,
    summary="Assign class-sections and/or individual enrollments",
)
async def assign_students(
    db: DbSession, actor: StudentE, exam_id: int, body: OnlineExamStudentsAssign
) -> OnlineExamAssignResult:
    return await exam_service.assign_students(db, actor, exam_id, body)


@router.delete(
    "/online-exams/{exam_id}/students/{exam_student_id}",
    status_code=NO_CONTENT,
    summary="Unassign a student who has not attempted the exam",
)
async def remove_student(
    db: DbSession, actor: StudentE, exam_id: int, exam_student_id: int
) -> None:
    await exam_service.remove_student(db, actor, exam_id, exam_student_id)


# --- Attempts & evaluation ----------------------------------------------------------------------


@router.get(
    "/online-exams/{exam_id}/attempts",
    response_model=Page[OnlineAttemptRead],
    summary="Attempts of the exam (including abandoned / auto-submitted ones)",
)
async def list_attempts(
    db: DbSession,
    _: AttemptV,
    exam_id: int,
    params: Params,
    status_filter: Annotated[OnlineAttemptStatus | None, Query(alias="status")] = None,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    pending_evaluation: Annotated[bool, Query()] = False,
) -> Page[OnlineAttemptRead]:
    return await attempt_service.list_attempts(
        db,
        exam_id,
        params,
        status=status_filter,
        class_section_id=class_section_id,
        pending_only=pending_evaluation,
    )


@router.get(
    "/online-exams/{exam_id}/attempts/{attempt_id}",
    response_model=OnlineAttemptDetail,
    summary="An attempt with every answer, the correct options and marks",
)
async def attempt_detail(
    db: DbSession, _: AttemptV, exam_id: int, attempt_id: int
) -> OnlineAttemptDetail:
    return await attempt_service.attempt_detail(db, exam_id, attempt_id)


@router.put(
    "/online-exams/{exam_id}/attempts/{attempt_id}/items/{item_id}/evaluation",
    response_model=OnlineAttemptDetail,
    summary="Mark a descriptive answer (0..question marks)",
)
async def evaluate(
    db: DbSession,
    actor: ExamE,
    exam_id: int,
    attempt_id: int,
    item_id: int,
    body: OnlineEvaluationInput,
) -> OnlineAttemptDetail:
    return await attempt_service.evaluate(db, actor, exam_id, attempt_id, item_id, body)


# --- Results ------------------------------------------------------------------------------------


@router.get(
    "/online-exams/{exam_id}/results",
    response_model=OnlineExamResults,
    summary="Results: score, percentage, pass/fail and competition rank per student",
)
async def results(
    db: DbSession,
    _: ExamV,
    exam_id: int,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    format: Format = "json",
) -> OnlineExamResults | Response:
    report = await results_service.exam_results(db, exam_id, class_section_id)
    if format == "csv":
        return csv_response(results_service.results_csv(report), f"online-exam-{exam_id}.csv")
    return report


@router.post(
    "/online-exams/{exam_id}/results/publish",
    response_model=OnlineExamRead,
    summary="Publish results (window closed, nothing in progress or left to evaluate)",
)
async def publish_results(
    db: DbSession, actor: ExamE, queue: QueueDep, exam_id: int
) -> OnlineExamRead:
    return await results_service.publish_results(db, actor, exam_id, queue=queue)


@router.post(
    "/online-exams/{exam_id}/results/unpublish",
    response_model=OnlineExamRead,
    summary="Hide published results again",
)
async def unpublish_results(db: DbSession, actor: ExamE, exam_id: int) -> OnlineExamRead:
    return await results_service.unpublish_results(db, actor, exam_id)


# --- Reports ------------------------------------------------------------------------------------


@router.get(
    "/online-exam-reports/exam-wise",
    response_model=OnlineExamResults,
    summary="Exam-wise result report (per student, optional class-section)",
)
async def exam_wise_report(
    db: DbSession,
    _: ExamWiseV,
    exam_id: Annotated[int, Query(ge=1)],
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    format: Format = "json",
) -> OnlineExamResults | Response:
    report = await results_service.exam_results(db, exam_id, class_section_id)
    if format == "csv":
        return csv_response(results_service.results_csv(report), f"exam-wise-{exam_id}.csv")
    return report


@router.get(
    "/online-exam-reports/exams",
    response_model=OnlineExamsReport,
    summary="Exams report: one row per exam starting in the period",
)
async def exams_report(
    db: DbSession,
    _: ExamsReportV,
    year: AcademicYearDep,
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    format: Format = "json",
) -> OnlineExamsReport | Response:
    report = await results_service.exams_report(db, year, date_from, date_to)
    if format == "csv":
        return csv_response(results_service.exams_csv(report), "online-exams-report.csv")
    return report


@router.get(
    "/online-exam-reports/attempts",
    response_model=OnlineAttemptsReport,
    summary="Attempt report: every attempt started in the period",
)
async def attempts_report(
    db: DbSession,
    _: AttemptReportV,
    year: AcademicYearDep,
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    exam_id: Annotated[int | None, Query(ge=1)] = None,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    status_filter: Annotated[OnlineAttemptStatus | None, Query(alias="status")] = None,
    format: Format = "json",
) -> OnlineAttemptsReport | Response:
    report = await results_service.attempts_report(
        db,
        year,
        date_from=date_from,
        date_to=date_to,
        exam_id=exam_id,
        class_section_id=class_section_id,
        status=status_filter,
    )
    if format == "csv":
        return csv_response(results_service.attempts_csv(report), "online-exam-attempts.csv")
    return report


@router.get(
    "/online-exam-reports/ranks",
    response_model=OnlineExamResults,
    summary="Rank report (competition ranking across the exam)",
)
async def rank_report(
    db: DbSession,
    _: RankReportV,
    exam_id: Annotated[int, Query(ge=1)],
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    format: Format = "json",
) -> OnlineExamResults | Response:
    report = await results_service.exam_results(db, exam_id, class_section_id)
    ranked = [r for r in report.rows if r.rank is not None]
    report = report.model_copy(update={"rows": ranked})
    if format == "csv":
        return csv_response(results_service.results_csv(report), f"rank-report-{exam_id}.csv")
    return report
