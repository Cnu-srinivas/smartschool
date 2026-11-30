"""Offline examinations API (staff + portal)."""

from __future__ import annotations

from typing import Annotated, Literal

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
from app.core.errors import ValidationFailed
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.exams import marks_service, notifications, results_service, service
from app.modules.exams.models import ExamType, TemplateKind
from app.modules.exams.schemas import (
    AssignResult,
    ConsolidatedResults,
    DivisionCreate,
    DivisionRead,
    DivisionUpdate,
    ExamCreate,
    ExamGroupCreate,
    ExamGroupRead,
    ExamGroupUpdate,
    ExamRead,
    ExamResults,
    ExamStudentRead,
    ExamStudentsAssign,
    ExamStudentUpdate,
    ExamSubjectCreate,
    ExamSubjectRead,
    ExamSubjectUpdate,
    ExamUpdate,
    GenerateRanks,
    GradingScaleCreate,
    GradingScaleRead,
    GradingScaleUpdate,
    ImportResult,
    LinkRead,
    LinksUpdate,
    MarksGrid,
    MarksSave,
    MarksSaveResult,
    Option,
    PortalExamResult,
    PortalExamSummary,
    RankReport,
    ScheduleRow,
    TemplateCreate,
    TemplateRead,
    TemplateUpdate,
)
from app.workers.queue import JobQueue, get_queue

router = APIRouter(tags=["exams"])


ANY_EXAM = (
    "exam_group:view",
    "exam:view",
    "exam_subject:view",
    "exam_schedule:view",
    "exam_student:view",
    "exam_marks:view",
    "exam_result:view",
    "print_admit_card:view",
    "print_marksheet:view",
    "exam_marks_report:view",
    "rank_report:view",
    "link_exam:view",
    "generate_rank:view",
    "exam_publish:view",
    "marks_import:view",
)
CanAnyExam = Annotated[CurrentUser, Depends(require_any_permission(*ANY_EXAM))]
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
Portal = Annotated[CurrentUser, Depends(require_portal_user())]
Format = Annotated[Literal["json", "csv"], Query()]
ClassSectionQ = Annotated[int, Query(ge=1)]


def _a(resource: str, action: str) -> type[CurrentUser]:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]  # type: ignore[return-value]


GradeV, GradeA, GradeE, GradeD = (_a("marks_grade", a) for a in ("view", "add", "edit", "delete"))
DivV, DivA, DivE, DivD = (_a("marks_division", a) for a in ("view", "add", "edit", "delete"))
GroupV, GroupA, GroupE, GroupD = (_a("exam_group", a) for a in ("view", "add", "edit", "delete"))
ExamV, ExamA, ExamE, ExamD = (_a("exam", a) for a in ("view", "add", "edit", "delete"))
SubjectV, SubjectE = _a("exam_subject", "view"), _a("exam_subject", "edit")
ScheduleV = _a("exam_schedule", "view")
StudentV, StudentE = _a("exam_student", "view"), _a("exam_student", "edit")
MarksV, MarksE = _a("exam_marks", "view"), _a("exam_marks", "edit")
ImportV, ImportA = _a("marks_import", "view"), _a("marks_import", "add")
PublishE = _a("exam_publish", "edit")
LinkV, LinkE = _a("link_exam", "view"), _a("link_exam", "edit")
RankE = _a("generate_rank", "edit")
ResultV = _a("exam_result", "view")
RankReportV = _a("rank_report", "view")
MarksReportV = _a("exam_marks_report", "view")
AdmitV = _a("print_admit_card", "view")
MarksheetV = _a("print_marksheet", "view")
TemplateAny = Annotated[
    CurrentUser,
    Depends(require_any_permission("design_admit_card:view", "design_marksheet:view")),
]
TemplateWrite = Annotated[
    CurrentUser,
    Depends(
        require_any_permission(
            "design_admit_card:add",
            "design_admit_card:edit",
            "design_admit_card:delete",
            "design_marksheet:add",
            "design_marksheet:edit",
            "design_marksheet:delete",
        )
    ),
]


def csv_response(content: str, filename: str) -> Response:
    return Response(
        content=content.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def pdf_response(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- Lookups -------------------------------------------------------------------------------


@router.get("/exam-lookups/class-sections", response_model=list[Option], summary="Class sections")
async def lookup_class_sections(db: DbSession, _: CanAnyExam) -> list[Option]:
    return await service.class_section_options(db)


@router.get("/exam-lookups/subjects", response_model=list[Option], summary="Subjects")
async def lookup_subjects(db: DbSession, _: CanAnyExam) -> list[Option]:
    return await service.subject_options(db)


# --- Grading scales ------------------------------------------------------------------------


@router.get("/grading-scales", response_model=Page[GradingScaleRead], summary="Grading scales")
async def list_scales(db: DbSession, _: GradeV, params: Params) -> Page[GradingScaleRead]:
    return await service.list_scales(db, params)


@router.get("/grading-scales/{scale_id}", response_model=GradingScaleRead, summary="Grading scale")
async def get_scale(db: DbSession, _: GradeV, scale_id: int) -> GradingScaleRead:
    return await service.read_scale(db, scale_id)


@router.post(
    "/grading-scales",
    response_model=GradingScaleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a grading scale (bands validated: no overlap, cover 0-100)",
)
async def create_scale(db: DbSession, actor: GradeA, body: GradingScaleCreate) -> GradingScaleRead:
    return await service.create_scale(db, actor, body)


@router.patch(
    "/grading-scales/{scale_id}",
    response_model=GradingScaleRead,
    summary="Update a grading scale (bands are replaced as a whole)",
)
async def update_scale(
    db: DbSession, actor: GradeE, scale_id: int, body: GradingScaleUpdate
) -> GradingScaleRead:
    return await service.update_scale(db, actor, scale_id, body)


@router.delete(
    "/grading-scales/{scale_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete scale"
)
async def delete_scale(db: DbSession, actor: GradeD, scale_id: int) -> None:
    await service.delete_scale(db, actor, scale_id)


# --- Divisions -----------------------------------------------------------------------------


@router.get("/mark-divisions", response_model=list[DivisionRead], summary="Mark divisions")
async def list_divisions(db: DbSession, _: DivV) -> list[DivisionRead]:
    return await service.list_divisions(db)


@router.post(
    "/mark-divisions",
    response_model=DivisionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a division",
)
async def create_division(db: DbSession, actor: DivA, body: DivisionCreate) -> DivisionRead:
    return await service.create_division(db, actor, body)


@router.patch(
    "/mark-divisions/{division_id}", response_model=DivisionRead, summary="Update a division"
)
async def update_division(
    db: DbSession, actor: DivE, division_id: int, body: DivisionUpdate
) -> DivisionRead:
    return await service.update_division(db, actor, division_id, body)


@router.delete(
    "/mark-divisions/{division_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a division",
)
async def delete_division(db: DbSession, actor: DivD, division_id: int) -> None:
    await service.delete_division(db, actor, division_id)


# --- Exam groups ---------------------------------------------------------------------------


@router.get("/exam-groups", response_model=Page[ExamGroupRead], summary="Exam groups")
async def list_groups(
    db: DbSession,
    _: GroupV,
    params: Params,
    exam_type: Annotated[ExamType | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[ExamGroupRead]:
    return await service.list_groups(db, params, exam_type, is_active)


@router.get("/exam-groups/{group_id}", response_model=ExamGroupRead, summary="Exam group")
async def get_group(db: DbSession, _: GroupV, group_id: int) -> ExamGroupRead:
    return await service.read_group(db, group_id)


@router.post(
    "/exam-groups",
    response_model=ExamGroupRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an exam group",
)
async def create_group(db: DbSession, actor: GroupA, body: ExamGroupCreate) -> ExamGroupRead:
    return await service.create_group(db, actor, body)


@router.patch("/exam-groups/{group_id}", response_model=ExamGroupRead, summary="Update group")
async def update_group(
    db: DbSession, actor: GroupE, group_id: int, body: ExamGroupUpdate
) -> ExamGroupRead:
    return await service.update_group(db, actor, group_id, body)


@router.delete(
    "/exam-groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete group"
)
async def delete_group(db: DbSession, actor: GroupD, group_id: int) -> None:
    await service.delete_group(db, actor, group_id)


@router.get(
    "/exam-groups/{group_id}/links",
    response_model=list[LinkRead],
    summary="Linked exams with weightages (academic year)",
)
async def get_links(
    db: DbSession, _: LinkV, year: AcademicYearDep, group_id: int
) -> list[LinkRead]:
    return await service.read_links(db, group_id, year)


@router.put(
    "/exam-groups/{group_id}/links",
    response_model=list[LinkRead],
    summary="Replace the linked exams (weightages must sum to 100; [] clears)",
)
async def put_links(
    db: DbSession, actor: LinkE, year: AcademicYearDep, group_id: int, body: LinksUpdate
) -> list[LinkRead]:
    return await service.update_links(db, actor, group_id, year, body)


@router.get(
    "/exam-groups/{group_id}/consolidated-results",
    response_model=ConsolidatedResults,
    summary="Weighted consolidated result of the linked exams",
)
async def consolidated(
    db: DbSession,
    _: ResultV,
    year: AcademicYearDep,
    group_id: int,
    class_section_id: ClassSectionQ,
) -> ConsolidatedResults:
    return await results_service.consolidated(db, group_id, year, class_section_id)


# --- Exams ---------------------------------------------------------------------------------


@router.get("/exams", response_model=Page[ExamRead], summary="Exams of the academic year")
async def list_exams(
    db: DbSession,
    _: ExamV,
    year: AcademicYearDep,
    params: Params,
    exam_group_id: Annotated[int | None, Query(ge=1)] = None,
    is_published: Annotated[bool | None, Query()] = None,
) -> Page[ExamRead]:
    return await service.list_exams(db, params, year, exam_group_id, is_published)


@router.get("/exams/{exam_id}", response_model=ExamRead, summary="Exam")
async def get_exam(db: DbSession, _: CanAnyExam, exam_id: int) -> ExamRead:
    return await service.read_exam(db, exam_id)


@router.post(
    "/exams",
    response_model=ExamRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an exam in a group (for the selected academic year)",
)
async def create_exam(
    db: DbSession, actor: ExamA, year: AcademicYearDep, body: ExamCreate
) -> ExamRead:
    return await service.create_exam(db, actor, year, body)


@router.patch("/exams/{exam_id}", response_model=ExamRead, summary="Update an exam")
async def update_exam(db: DbSession, actor: ExamE, exam_id: int, body: ExamUpdate) -> ExamRead:
    return await service.update_exam(db, actor, exam_id, body)


@router.delete("/exams/{exam_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete exam")
async def delete_exam(db: DbSession, actor: ExamD, exam_id: int) -> None:
    await service.delete_exam(db, actor, exam_id)


@router.post("/exams/{exam_id}/publish", response_model=ExamRead, summary="Publish results")
async def publish(db: DbSession, actor: PublishE, queue: QueueDep, exam_id: int) -> ExamRead:
    exam, changed = await results_service.set_published(db, actor, exam_id, published=True)
    read = await service.exam_read(db, exam)
    if changed:
        await notifications.notify_results_published(db, exam_id, queue=queue, actor_id=actor.id)
    return read


@router.post("/exams/{exam_id}/unpublish", response_model=ExamRead, summary="Unpublish results")
async def unpublish(db: DbSession, actor: PublishE, exam_id: int) -> ExamRead:
    exam, _ = await results_service.set_published(db, actor, exam_id, published=False)
    return await service.exam_read(db, exam)


# --- Subjects / schedule -------------------------------------------------------------------


@router.get(
    "/exams/{exam_id}/subjects", response_model=list[ExamSubjectRead], summary="Exam subjects"
)
async def list_subjects(
    db: DbSession,
    _: SubjectV,
    exam_id: int,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
) -> list[ExamSubjectRead]:
    return await service.list_subjects(db, exam_id, class_section_id)


@router.post(
    "/exams/{exam_id}/subjects",
    response_model=ExamSubjectRead,
    status_code=status.HTTP_201_CREATED,
    summary="Schedule a subject paper for a class-section",
)
async def create_subject(
    db: DbSession, actor: SubjectE, exam_id: int, body: ExamSubjectCreate
) -> ExamSubjectRead:
    return await service.create_subject(db, actor, exam_id, body)


@router.patch(
    "/exams/{exam_id}/subjects/{exam_subject_id}",
    response_model=ExamSubjectRead,
    summary="Update a subject paper",
)
async def update_subject(
    db: DbSession, actor: SubjectE, exam_id: int, exam_subject_id: int, body: ExamSubjectUpdate
) -> ExamSubjectRead:
    return await service.update_subject(db, actor, exam_id, exam_subject_id, body)


@router.delete(
    "/exams/{exam_id}/subjects/{exam_subject_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a subject paper (only without marks)",
)
async def delete_subject(
    db: DbSession, actor: SubjectE, exam_id: int, exam_subject_id: int
) -> None:
    await service.delete_subject(db, actor, exam_id, exam_subject_id)


@router.get("/exam-schedule", response_model=list[ScheduleRow], summary="Exam schedule")
async def exam_schedule(
    db: DbSession,
    _: ScheduleV,
    year: AcademicYearDep,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    exam_id: Annotated[int | None, Query(ge=1)] = None,
) -> list[ScheduleRow]:
    return await service.schedule(db, year, class_section_id, exam_id)


# --- Students ------------------------------------------------------------------------------


@router.get(
    "/exams/{exam_id}/students", response_model=list[ExamStudentRead], summary="Exam students"
)
async def list_students(
    db: DbSession,
    _: StudentV,
    exam_id: int,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
) -> list[ExamStudentRead]:
    return await service.list_students(db, exam_id, class_section_id)


@router.post(
    "/exams/{exam_id}/students",
    response_model=AssignResult,
    summary="Assign students (default: every active enrollment of the class-section)",
)
async def assign_students(
    db: DbSession, actor: StudentE, exam_id: int, body: ExamStudentsAssign
) -> AssignResult:
    return await service.assign_students(db, actor, exam_id, body)


@router.patch(
    "/exams/{exam_id}/students/{exam_student_id}",
    response_model=ExamStudentRead,
    summary="Set exam roll number / teacher remark",
)
async def update_student(
    db: DbSession, actor: StudentE, exam_id: int, exam_student_id: int, body: ExamStudentUpdate
) -> ExamStudentRead:
    return await service.update_student(db, actor, exam_id, exam_student_id, body)


@router.delete(
    "/exams/{exam_id}/students/{exam_student_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a student from the exam (only without marks)",
)
async def remove_student(
    db: DbSession, actor: StudentE, exam_id: int, exam_student_id: int
) -> None:
    await service.remove_student(db, actor, exam_id, exam_student_id)


# --- Marks ---------------------------------------------------------------------------------


@router.get(
    "/exams/{exam_id}/subjects/{exam_subject_id}/marks",
    response_model=MarksGrid,
    summary="Marks entry grid of a subject paper",
)
async def marks_grid(db: DbSession, _: MarksV, exam_id: int, exam_subject_id: int) -> MarksGrid:
    return await marks_service.read_grid(db, exam_id, exam_subject_id)


@router.put(
    "/exams/{exam_id}/subjects/{exam_subject_id}/marks",
    response_model=MarksSaveResult,
    summary="Bulk save marks (validated 0..max, all-or-nothing, idempotent)",
)
async def save_marks(
    db: DbSession, actor: MarksE, exam_id: int, exam_subject_id: int, body: MarksSave
) -> MarksSaveResult:
    return await marks_service.save_marks(db, actor, exam_id, exam_subject_id, body)


@router.get(
    "/exams/{exam_id}/subjects/{exam_subject_id}/marks/template",
    summary="CSV template for marks import (pre-filled with the students)",
    response_class=Response,
)
async def marks_template(db: DbSession, _: ImportV, exam_id: int, exam_subject_id: int) -> Response:
    content = await marks_service.template_csv(db, exam_id, exam_subject_id)
    return csv_response(content, f"marks-{exam_id}-{exam_subject_id}.csv")


@router.post(
    "/exams/{exam_id}/subjects/{exam_subject_id}/marks/import",
    response_model=ImportResult,
    summary="Import marks from CSV (dry_run=true only validates)",
)
async def import_marks(
    db: DbSession,
    actor: ImportA,
    exam_id: int,
    exam_subject_id: int,
    file: Annotated[UploadFile, File()],
    dry_run: Annotated[bool, Query()] = False,
) -> ImportResult:
    content = await file.read(marks_service.MAX_IMPORT_BYTES + 1)
    if not content:
        raise ValidationFailed("The file is empty", code="invalid_file")
    return await marks_service.import_marks(
        db, actor, exam_id, exam_subject_id, content, dry_run=dry_run
    )


# --- Results / ranks -----------------------------------------------------------------------


@router.get(
    "/exams/{exam_id}/results",
    response_model=ExamResults,
    summary="Computed results of a class-section (totals, grades, pass/fail, live ranks)",
)
async def exam_results(
    db: DbSession,
    _: ResultV,
    exam_id: int,
    class_section_id: ClassSectionQ,
    format: Format = "json",
) -> ExamResults | Response:
    report = await results_service.results(db, exam_id, class_section_id)
    if format == "csv":
        return csv_response(results_service.results_csv(report), f"results-{exam_id}.csv")
    return report


@router.get(
    "/exams/{exam_id}/marks-report",
    response_model=ExamResults,
    summary="Exam marks report (same data as results, for the reports menu)",
)
async def marks_report(
    db: DbSession,
    _: MarksReportV,
    exam_id: int,
    class_section_id: ClassSectionQ,
    format: Format = "json",
) -> ExamResults | Response:
    report = await results_service.results(db, exam_id, class_section_id)
    if format == "csv":
        return csv_response(results_service.results_csv(report), f"marks-report-{exam_id}.csv")
    return report


@router.post(
    "/exams/{exam_id}/ranks",
    response_model=RankReport,
    summary="Generate and store ranks for a class-section",
)
async def generate_ranks(
    db: DbSession, actor: RankE, exam_id: int, body: GenerateRanks
) -> RankReport:
    return await results_service.generate_ranks(db, actor, exam_id, body.class_section_id)


@router.get(
    "/exams/{exam_id}/rank-report", response_model=RankReport, summary="Stored ranks (rank report)"
)
async def rank_report(
    db: DbSession, _: RankReportV, exam_id: int, class_section_id: ClassSectionQ
) -> RankReport:
    return await results_service.rank_report(db, exam_id, class_section_id)


# --- PDFs ----------------------------------------------------------------------------------


@router.get(
    "/exams/{exam_id}/marksheets.pdf",
    summary="Marksheet PDF (one page per student)",
    response_class=Response,
)
async def marksheets_pdf(
    db: DbSession,
    _: MarksheetV,
    storage: StorageDep,
    exam_id: int,
    class_section_id: ClassSectionQ,
    exam_student_id: Annotated[int | None, Query(ge=1)] = None,
    template_id: Annotated[int | None, Query(ge=1)] = None,
) -> Response:
    pdf = await results_service.marksheet_pdf(
        db, storage, exam_id, class_section_id, exam_student_id, template_id
    )
    return pdf_response(pdf, f"marksheets-{exam_id}.pdf")


@router.get("/exams/{exam_id}/admit-cards.pdf", summary="Admit cards PDF", response_class=Response)
async def admit_cards_pdf(
    db: DbSession,
    _: AdmitV,
    storage: StorageDep,
    exam_id: int,
    class_section_id: ClassSectionQ,
    exam_student_id: Annotated[int | None, Query(ge=1)] = None,
    template_id: Annotated[int | None, Query(ge=1)] = None,
) -> Response:
    pdf = await results_service.admit_card_pdf(
        db, storage, exam_id, class_section_id, exam_student_id, template_id
    )
    return pdf_response(pdf, f"admit-cards-{exam_id}.pdf")


# --- Print templates -----------------------------------------------------------------------


@router.get(
    "/exam-print-templates",
    response_model=list[TemplateRead],
    summary="Admit card / marksheet designs",
)
async def list_templates(
    db: DbSession, actor: TemplateAny, kind: Annotated[TemplateKind | None, Query()] = None
) -> list[TemplateRead]:
    return await service.list_templates(db, actor, kind)


@router.post(
    "/exam-print-templates",
    response_model=TemplateRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a design (design_admit_card:add / design_marksheet:add by kind)",
)
async def create_template(
    db: DbSession, actor: TemplateWrite, body: TemplateCreate
) -> TemplateRead:
    return await service.create_template(db, actor, body)


@router.patch(
    "/exam-print-templates/{template_id}", response_model=TemplateRead, summary="Update a design"
)
async def update_template(
    db: DbSession, actor: TemplateWrite, template_id: int, body: TemplateUpdate
) -> TemplateRead:
    return await service.update_template(db, actor, template_id, body)


@router.delete(
    "/exam-print-templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a design",
)
async def delete_template(db: DbSession, actor: TemplateWrite, template_id: int) -> None:
    await service.delete_template(db, actor, template_id)


# --- Portal --------------------------------------------------------------------------------


@router.get(
    "/portal/students/{student_id}/exam-results",
    response_model=list[PortalExamSummary],
    tags=["portal"],
    summary="Published exam results of a student (own / linked child)",
)
async def portal_exams(db: DbSession, current: Portal, student_id: int) -> list[PortalExamSummary]:
    return await results_service.portal_exams(db, current, student_id)


@router.get(
    "/portal/students/{student_id}/exam-results/{exam_id}",
    response_model=PortalExamResult,
    tags=["portal"],
    summary="A published exam result with subject details",
)
async def portal_result(
    db: DbSession, current: Portal, student_id: int, exam_id: int
) -> PortalExamResult:
    return await results_service.portal_result(db, current, student_id, exam_id)


@router.get(
    "/portal/students/{student_id}/exam-results/{exam_id}/marksheet.pdf",
    tags=["portal"],
    summary="Marksheet PDF of a published exam",
    response_class=Response,
)
async def portal_marksheet(
    db: DbSession,
    current: Portal,
    storage: StorageDep,
    student_id: int,
    exam_id: int,
) -> Response:
    pdf = await results_service.portal_marksheet(db, storage, current, student_id, exam_id)
    return pdf_response(pdf, f"marksheet-{exam_id}.pdf")


@router.get(
    "/portal/students/{student_id}/exam-schedule",
    response_model=list[ScheduleRow],
    tags=["portal"],
    summary="Exam schedule of the student's class-section",
)
async def portal_schedule(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int
) -> list[ScheduleRow]:
    return await results_service.portal_schedule(db, current, student_id, year)
