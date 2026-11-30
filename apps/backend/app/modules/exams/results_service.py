"""Results, ranks, consolidation, publishing, PDFs and the portal views.

All numbers come from ``computation.py``; this module only loads data and shapes responses.
"""

from __future__ import annotations

import base64
import csv
import io
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.ownership import ensure_student_access
from app.core.pdf import render_pdf
from app.core.storage import Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import Subject
from app.modules.core_students.models import Enrollment, Student
from app.modules.exams import computation as calc
from app.modules.exams import service as setup
from app.modules.exams.models import (
    Exam,
    ExamGroup,
    ExamMark,
    ExamPrintTemplate,
    ExamStudent,
    ExamSubject,
    GradingScale,
    TemplateKind,
)
from app.modules.exams.schemas import (
    ConsolidatedComponent,
    ConsolidatedResults,
    ConsolidatedRow,
    ConsolidatedSubjectRead,
    ExamResults,
    PortalExamResult,
    PortalExamSummary,
    RankReport,
    RankReportRow,
    ResultRow,
    ResultSubjectColumn,
    ScheduleRow,
    SubjectResultRead,
)
from app.modules.files.models import StoredFile
from app.modules.settings import repository as settings_repo
from app.modules.settings import service as settings_service
from app.modules.users.models import UserType


@dataclass(slots=True)
class Computed:
    exam: Exam
    group: ExamGroup
    rules: calc.ExamRules
    specs: list[calc.SubjectSpec]
    subjects: list[ExamSubject]
    rows: list[tuple[ExamStudent, Enrollment, Student, calc.StudentResult]]


async def _rules(db: AsyncSession, exam: Exam) -> tuple[ExamGroup, calc.ExamRules]:
    group = await setup.group_or_404(db, exam.exam_group_id)
    scale = await db.get(GradingScale, group.grading_scale_id) if group.grading_scale_id else None
    return group, calc.ExamRules(
        exam_type=group.exam_type,
        bands=setup.bands_of(scale),
        overall_pass_percent=exam.overall_pass_percent,
        absent_policy=group.absent_policy,
        rank_method=group.rank_method,
    )


async def compute(db: AsyncSession, exam: Exam, class_section_id: int) -> Computed:
    group, rules = await _rules(db, exam)
    subjects = await setup.exam_subjects(db, exam.id, class_section_id)
    names = {
        s.id: s.name
        for s in (
            await db.execute(
                select(Subject).where(Subject.id.in_([x.subject_id for x in subjects]))
            )
        ).scalars()
    }
    specs = [
        calc.SubjectSpec(
            s.id,
            s.subject_id,
            names.get(s.subject_id, ""),
            s.max_marks,
            s.pass_marks,
            s.credit_hours,
        )
        for s in subjects
    ]
    marks: dict[int, dict[int, calc.MarkEntry]] = {}
    if subjects:
        stmt = select(ExamMark).where(ExamMark.exam_subject_id.in_([s.id for s in subjects]))
        for m in (await db.execute(stmt.execution_options(populate_existing=True))).scalars():
            marks.setdefault(m.exam_student_id, {})[m.exam_subject_id] = calc.MarkEntry(
                m.status, m.marks
            )
    rows = []
    for es, enrollment, student in await setup.student_rows(db, exam.id, class_section_id):
        result = calc.compute_student(rules, specs, marks.get(es.id, {}), key=es.id)
        rows.append((es, enrollment, student, result))
    calc.assign_ranks([r[3] for r in rows], rules.rank_method, calc.rank_key(rules.exam_type))
    return Computed(exam, group, rules, specs, subjects, rows)


def _subject_reads(result: calc.StudentResult) -> list[SubjectResultRead]:
    return [
        SubjectResultRead(
            exam_subject_id=s.exam_subject_id,
            subject_id=s.subject_id,
            name=s.name,
            status=s.status,
            marks=s.marks,
            max_marks=s.max_marks,
            pass_marks=s.pass_marks,
            credit_hours=s.credit_hours,
            counted=s.counted,
            percentage=s.percentage,
            grade=s.grade,
            grade_point=s.grade_point,
            passed=s.passed,
        )
        for s in result.subjects
    ]


async def results(db: AsyncSession, exam_id: int, class_section_id: int) -> ExamResults:
    exam = await setup.exam_or_404(db, exam_id)
    cs = await setup.class_section_or_404(db, class_section_id)
    data = await compute(db, exam, cs.id)
    divisions = await setup.division_ranges(db)
    rows = [
        ResultRow(
            exam_student_id=es.id,
            enrollment_id=enrollment.id,
            student_id=student.id,
            admission_no=student.admission_no,
            full_name=student.full_name,
            roll_no=es.exam_roll_no if exam.use_exam_roll_no else enrollment.roll_no,
            subjects=_subject_reads(r),
            total_obtained=r.total_obtained,
            total_max=r.total_max,
            percentage=r.percentage,
            grade=r.grade,
            grade_point=r.grade_point,
            gpa=r.gpa,
            division=calc.division_for(divisions, r.percentage),
            status=r.status,
            rank=r.rank,
            stored_rank=es.rank,
            teacher_remark=es.teacher_remark,
        )
        for es, enrollment, student, r in data.rows
    ]
    return ExamResults(
        exam=await setup.exam_read(db, exam),
        class_section_id=cs.id,
        class_section_label=cs.label,
        exam_type=data.group.exam_type,
        rank_method=data.group.rank_method,
        subjects=[
            ResultSubjectColumn(
                exam_subject_id=s.exam_subject_id,
                subject_id=s.subject_id,
                name=s.name,
                max_marks=s.max_marks,
                pass_marks=s.pass_marks,
                credit_hours=s.credit_hours,
            )
            for s in data.specs
        ],
        rows=rows,
        passed=sum(1 for r in rows if r.status == calc.PASS),
        failed=sum(1 for r in rows if r.status == calc.FAIL),
        incomplete=sum(1 for r in rows if r.status == calc.INCOMPLETE),
    )


def _cell(value: object) -> object:
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def results_csv(report: ExamResults) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "rank",
            "admission_no",
            "roll_no",
            "name",
            *[s.name for s in report.subjects],
            "total",
            "max",
            "percentage",
            "grade",
            "gpa",
            "division",
            "result",
        ]
    )
    for row in report.rows:
        marks = [s.marks if s.status == "present" else s.status for s in row.subjects]
        writer.writerow(
            [
                _cell(v)
                for v in (
                    row.rank,
                    row.admission_no,
                    row.roll_no,
                    row.full_name,
                    *marks,
                    row.total_obtained,
                    row.total_max,
                    row.percentage,
                    row.grade,
                    row.gpa,
                    row.division,
                    row.status,
                )
            ]
        )
    return buffer.getvalue()


# --- Ranks / publish -----------------------------------------------------------------------


async def generate_ranks(
    db: AsyncSession, actor: CurrentUser, exam_id: int, class_section_id: int
) -> RankReport:
    exam = await setup.exam_or_404(db, exam_id)
    await setup.class_section_or_404(db, class_section_id)
    data = await compute(db, exam, class_section_id)
    for es, _, _, result in data.rows:
        es.rank = result.rank
    exam.ranks_generated_at = utcnow()
    await audit.record(
        db,
        actor,
        "generate_ranks",
        "exam",
        exam.id,
        {"class_section_id": class_section_id, "ranked": sum(1 for r in data.rows if r[3].rank)},
    )
    await db.commit()
    return await rank_report(db, exam_id, class_section_id)


async def rank_report(db: AsyncSession, exam_id: int, class_section_id: int) -> RankReport:
    exam = await setup.exam_or_404(db, exam_id)
    await setup.class_section_or_404(db, class_section_id)
    data = await compute(db, exam, class_section_id)
    rows = [
        RankReportRow(
            exam_student_id=es.id,
            admission_no=student.admission_no,
            full_name=student.full_name,
            roll_no=enrollment.roll_no,
            rank=es.rank,
            percentage=r.percentage,
            gpa=r.gpa,
            status=r.status,
        )
        for es, enrollment, student, r in data.rows
    ]
    rows.sort(key=lambda r: (r.rank is None, r.rank or 0, r.full_name))
    return RankReport(
        exam_id=exam.id,
        class_section_id=class_section_id,
        ranks_generated_at=exam.ranks_generated_at,
        rows=rows,
    )


async def set_published(
    db: AsyncSession, actor: CurrentUser, exam_id: int, *, published: bool
) -> tuple[Exam, bool]:
    """Publish/unpublish. Returns ``(exam, changed)``; the caller runs
    ``notifications.notify_results_published`` after a change to published (idempotent: a
    repeated publish changes nothing and notifies nobody)."""
    exam = await setup.exam_or_404(db, exam_id)
    if exam.is_published == published:
        return exam, False
    if published:
        subject_count = len(await setup.exam_subjects(db, exam.id, None))
        if not subject_count:
            raise Conflict("Add exam subjects before publishing", code="nothing_to_publish")
        exam.is_published = True
        exam.published_at = utcnow()
        exam.published_by_user_id = actor.id
    else:
        exam.is_published = False
    await audit.record(db, actor, "publish" if published else "unpublish", "exam", exam.id, {})
    await db.commit()
    return exam, True


# --- Consolidated (linked exams) -----------------------------------------------------------


async def consolidated(
    db: AsyncSession, group_id: int, year: AcademicYear, class_section_id: int
) -> ConsolidatedResults:
    group = await setup.group_or_404(db, group_id)
    cs = await setup.class_section_or_404(db, class_section_id)
    links = await setup.read_links(db, group.id, year)
    if not links:
        raise NotFound("No linked exams for this group and academic year", code="no_links")
    scale = await db.get(GradingScale, group.grading_scale_id) if group.grading_scale_id else None
    bands = setup.bands_of(scale)
    weights = [link.weightage for link in links]
    per_exam: list[dict[int, calc.StudentResult]] = []
    people: dict[int, tuple[Enrollment, Student]] = {}
    for link in links:
        exam = await setup.exam_or_404(db, link.exam_id)
        data = await compute(db, exam, cs.id)
        per_exam.append({enrollment.id: r for _, enrollment, _, r in data.rows})
        for _, enrollment, student, _ in data.rows:
            people[enrollment.id] = (enrollment, student)
    results = {
        enrollment_id: calc.consolidate(
            group.exam_type,
            bands,
            weights,
            [exam.get(enrollment_id) for exam in per_exam],
            pass_percent=group.consolidated_pass_percent,
            key=enrollment_id,
        )
        for enrollment_id in people
    }
    calc.assign_ranks(
        list(results.values()),  # type: ignore[arg-type]
        group.rank_method,
        (lambda r: r.gpa if r.gpa is not None else Decimal(-1))
        if group.exam_type.value == "gpa"
        else (lambda r: r.percentage if r.percentage is not None else Decimal(-1)),
    )
    divisions = await setup.division_ranges(db)
    rows = []
    for enrollment_id, (enrollment, student) in sorted(
        people.items(), key=lambda kv: (kv[1][0].roll_no or "~", kv[1][1].first_name)
    ):
        c = results[enrollment_id]
        rows.append(
            ConsolidatedRow(
                enrollment_id=enrollment_id,
                student_id=student.id,
                admission_no=student.admission_no,
                full_name=student.full_name,
                roll_no=enrollment.roll_no,
                components=[
                    ConsolidatedComponent(
                        exam_id=link.exam_id,
                        percentage=comp.percentage if comp else None,
                        gpa=comp.gpa if comp else None,
                        status=comp.status if comp else None,
                    )
                    for link, comp in zip(links, c.components, strict=True)
                ],
                subjects=[
                    ConsolidatedSubjectRead(
                        subject_id=s.subject_id, name=s.name, percentage=s.percentage, grade=s.grade
                    )
                    for s in c.subjects
                ],
                percentage=c.percentage,
                gpa=c.gpa,
                grade=c.grade,
                division=calc.division_for(divisions, c.percentage),
                status=c.status,
                rank=c.rank,
            )
        )
    return ConsolidatedResults(
        exam_group_id=group.id,
        class_section_id=cs.id,
        class_section_label=cs.label,
        exam_type=group.exam_type,
        links=links,
        rows=rows,
    )


# --- PDFs ----------------------------------------------------------------------------------


async def branding(db: AsyncSession, storage: Storage | None) -> dict[str, Any]:
    row = await settings_repo.get(db)
    logo: str | None = None
    if row and row.logo_file_id and storage is not None:
        file = await db.get(StoredFile, row.logo_file_id)
        if file and file.deleted_at is None and file.content_type.startswith("image/"):
            try:
                data = await storage.read(file.storage_key)
                logo = f"data:{file.content_type};base64,{base64.b64encode(data).decode()}"
            except (OSError, KeyError, ValueError):
                logo = None
    return {
        "name": row.name if row else "School",
        "address": row.address if row else None,
        "phone": row.phone if row else None,
        "email": row.email if row else None,
        "website": row.website if row else None,
        "logo": logo,
    }


async def _template(
    db: AsyncSession, kind: TemplateKind, template_id: int | None
) -> dict[str, Any]:
    row: ExamPrintTemplate | None
    if template_id:
        row = await setup.template_or_404(db, template_id)
        if row.kind is not kind:
            raise ValidationFailed("Template kind mismatch", details={"field": "template_id"})
    else:
        row = (
            await db.execute(
                select(ExamPrintTemplate).where(
                    ExamPrintTemplate.kind == kind,
                    ExamPrintTemplate.is_default.is_(True),
                    ExamPrintTemplate.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
    defaults: dict[str, Any] = {
        "heading": None,
        "subheading": None,
        "footer_text": None,
        "signature_left": None,
        "signature_middle": None,
        "signature_right": "Principal",
        "show_logo": True,
        "show_rank": True,
        "show_grade": True,
        "show_division": False,
        "show_teacher_remark": True,
    }
    if row is None:
        return defaults
    return {k: getattr(row, k) for k in defaults}


async def marksheet_pdf(
    db: AsyncSession,
    storage: Storage | None,
    exam_id: int,
    class_section_id: int,
    exam_student_id: int | None,
    template_id: int | None,
    *,
    only_published: bool = False,
) -> bytes:
    report = await results(db, exam_id, class_section_id)
    if only_published and not report.exam.is_published:
        raise NotFound("Exam not found")
    rows = [
        r for r in report.rows if exam_student_id is None or r.exam_student_id == exam_student_id
    ]
    if not rows:
        raise NotFound("No students to print")
    context = {
        "school": await branding(db, storage),
        "template": await _template(db, TemplateKind.MARKSHEET, template_id),
        "report": report.model_dump(mode="json"),
        "rows": [r.model_dump(mode="json") for r in rows],
        "grade_only": report.exam_type.value == "grade_only",
        "is_gpa": report.exam_type.value == "gpa",
        "generated_at": utcnow().date().isoformat(),
    }
    return await render_pdf("exams/marksheet.html", context)


async def admit_card_pdf(
    db: AsyncSession,
    storage: Storage | None,
    exam_id: int,
    class_section_id: int,
    exam_student_id: int | None,
    template_id: int | None,
) -> bytes:
    exam = await setup.exam_or_404(db, exam_id)
    cs = await setup.class_section_or_404(db, class_section_id)
    students = [
        s
        for s in await setup.list_students(db, exam.id, cs.id)
        if exam_student_id is None or s.id == exam_student_id
    ]
    if not students:
        raise NotFound("No students to print")
    schedule = await setup.schedule(db, await _year(db, exam), cs.id, exam.id)
    context = {
        "school": await branding(db, storage),
        "template": await _template(db, TemplateKind.ADMIT_CARD, template_id),
        "exam": (await setup.exam_read(db, exam)).model_dump(mode="json"),
        "class_section_label": cs.label,
        "use_exam_roll_no": exam.use_exam_roll_no,
        "students": [s.model_dump(mode="json") for s in students],
        "schedule": [r.model_dump(mode="json") for r in schedule],
    }
    return await render_pdf("exams/admit_card.html", context)


async def _year(db: AsyncSession, exam: Exam) -> AcademicYear:
    year = await db.get(AcademicYear, exam.academic_year_id)
    assert year is not None  # noqa: S101 - FK
    return year


# --- Portal --------------------------------------------------------------------------------


async def ensure_portal_feature(db: AsyncSession, current: CurrentUser) -> None:
    row = await settings_repo.get(db)
    if row is None:
        return
    panel = "student" if current.user_type is UserType.STUDENT else "parent"
    if not settings_service.effective_modules(row).get("examination", True) or not (
        settings_service.effective_portal(row, panel).get("examinations", False)
    ):
        raise PermissionDenied("This feature is disabled for the portal", code="feature_disabled")


async def _portal_entries(
    db: AsyncSession, current: CurrentUser, student_id: int
) -> list[tuple[Exam, ExamStudent, Enrollment]]:
    await ensure_portal_feature(db, current)
    await ensure_student_access(db, current, student_id)
    stmt = (
        select(Exam, ExamStudent, Enrollment)
        .join(ExamStudent, ExamStudent.exam_id == Exam.id)
        .join(Enrollment, Enrollment.id == ExamStudent.enrollment_id)
        .where(
            Enrollment.student_id == student_id,
            Exam.is_published.is_(True),
            Exam.deleted_at.is_(None),
        )
        .order_by(Exam.published_at.desc(), Exam.id.desc())
    )
    return [(r[0], r[1], r[2]) for r in (await db.execute(stmt)).all()]


async def _portal_result(
    db: AsyncSession, exam: Exam, es: ExamStudent, enrollment: Enrollment
) -> tuple[PortalExamSummary, calc.StudentResult]:
    data = await compute(db, exam, enrollment.class_section_id)
    result = next(r for e, _, _, r in data.rows if e.id == es.id)
    summary = PortalExamSummary(
        exam_id=exam.id,
        exam_name=exam.name,
        exam_group_name=data.group.name,
        exam_type=data.group.exam_type,
        published_at=exam.published_at,
        percentage=result.percentage,
        grade=result.grade,
        gpa=result.gpa,
        status=result.status,
        rank=es.rank if exam.ranks_generated_at else None,
    )
    return summary, result


async def portal_exams(
    db: AsyncSession, current: CurrentUser, student_id: int
) -> list[PortalExamSummary]:
    out = []
    for exam, es, enrollment in await _portal_entries(db, current, student_id):
        summary, _ = await _portal_result(db, exam, es, enrollment)
        out.append(summary)
    return out


async def _portal_entry(
    db: AsyncSession, current: CurrentUser, student_id: int, exam_id: int
) -> tuple[Exam, ExamStudent, Enrollment]:
    for entry in await _portal_entries(db, current, student_id):
        if entry[0].id == exam_id:
            return entry
    raise NotFound("Exam result not found")


async def portal_result(
    db: AsyncSession, current: CurrentUser, student_id: int, exam_id: int
) -> PortalExamResult:
    exam, es, enrollment = await _portal_entry(db, current, student_id, exam_id)
    summary, result = await _portal_result(db, exam, es, enrollment)
    return PortalExamResult(
        exam=summary,
        subjects=_subject_reads(result),
        total_obtained=result.total_obtained,
        total_max=result.total_max,
        division=calc.division_for(await setup.division_ranges(db), result.percentage),
        teacher_remark=es.teacher_remark,
    )


async def portal_marksheet(
    db: AsyncSession, storage: Storage | None, current: CurrentUser, student_id: int, exam_id: int
) -> bytes:
    exam, es, enrollment = await _portal_entry(db, current, student_id, exam_id)
    return await marksheet_pdf(
        db, storage, exam.id, enrollment.class_section_id, es.id, None, only_published=True
    )


async def portal_schedule(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> list[ScheduleRow]:
    await ensure_portal_feature(db, current)
    await ensure_student_access(db, current, student_id)
    stmt = select(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.academic_year_id == year.id
    )
    enrollment = (await db.execute(stmt)).scalar_one_or_none()
    if enrollment is None:
        return []
    assigned = set(
        (
            await db.execute(
                select(ExamStudent.exam_id).where(ExamStudent.enrollment_id == enrollment.id)
            )
        ).scalars()
    )
    rows = await setup.schedule(db, year, enrollment.class_section_id, None)
    return [r for r in rows if r.exam_id in assigned]
