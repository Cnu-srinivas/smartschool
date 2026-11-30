"""Homework evaluation report (legacy ``homework/evaluation_report``), JSON or CSV.

Per homework: roster size, submissions (of which late), students still pending, evaluations,
and the submission / evaluation rates (percent of the roster, two decimals, half-up).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailed
from app.modules.academic_years.models import AcademicYear
from app.modules.homework import common, service
from app.modules.homework.models import HomeworkAssignment
from app.modules.homework.schemas import (
    HomeworkEvaluationReport,
    HomeworkReportRow,
    HomeworkReportTotals,
    HomeworkStats,
    HomeworkStudentReport,
    HomeworkStudentReportRow,
)

MAX_ROWS = 2000
SUMMARY_HEADERS = (
    "Homework", "Class", "Subject", "Teacher", "Assigned", "Due", "Students", "Submitted",
    "Late", "Pending", "Evaluated", "Submission %", "Evaluation %",
)  # fmt: skip
STUDENT_HEADERS = (
    "Admission no", "Student", "Roll no", "State", "Submitted at", "Late", "Evaluation",
    "Marks", "Grade", "Remarks",
)  # fmt: skip


def report_row(hw: HomeworkAssignment, stats: HomeworkStats) -> HomeworkReportRow:
    return HomeworkReportRow(
        homework_id=hw.id,
        title=hw.title,
        class_section=hw.class_section.label,
        subject=hw.subject.name,
        staff_name=hw.staff.full_name if hw.staff else None,
        assign_date=hw.assign_date,
        due_date=hw.due_date,
        students=stats.students,
        submitted=stats.submitted,
        late=stats.late,
        pending=stats.pending,
        evaluated=stats.evaluated,
        submission_rate=common.rate(stats.submitted, stats.students),
        evaluation_rate=common.rate(stats.evaluated, stats.students),
    )


async def evaluation_report(
    db: AsyncSession,
    year: AcademicYear,
    *,
    class_section_id: int | None,
    subject_id: int | None,
    date_from: date | None,
    date_to: date | None,
) -> HomeworkEvaluationReport:
    if date_from and date_to and date_from > date_to:
        message = "date_from must be on or before date_to"
        raise ValidationFailed(message, details={"date_to": message})
    stmt = service.list_stmt(
        year.id,
        search=None,
        class_section_id=class_section_id,
        subject_id=subject_id,
        staff_id=None,
        state=None,
        today=await common.today(db),
        date_from=date_from,
        date_to=date_to,
    ).order_by(HomeworkAssignment.assign_date, HomeworkAssignment.id)
    rows = list((await db.execute(stmt.limit(MAX_ROWS))).scalars())
    stats = await service.stats_for(db, rows)
    report_rows = [report_row(h, stats[h.id]) for h in rows]
    students = sum(r.students for r in report_rows)
    submitted = sum(r.submitted for r in report_rows)
    return HomeworkEvaluationReport(
        rows=report_rows,
        totals=HomeworkReportTotals(
            homework=len(report_rows),
            students=students,
            submitted=submitted,
            late=sum(r.late for r in report_rows),
            pending=sum(r.pending for r in report_rows),
            evaluated=sum(r.evaluated for r in report_rows),
            submission_rate=common.rate(submitted, students),
        ),
    )


def summary_csv_rows(report: HomeworkEvaluationReport) -> list[list[object]]:
    return [
        [
            r.title, r.class_section, r.subject, r.staff_name, r.assign_date, r.due_date,
            r.students, r.submitted, r.late, r.pending, r.evaluated, r.submission_rate,
            r.evaluation_rate,
        ]
        for r in report.rows
    ]  # fmt: skip


async def student_report(db: AsyncSession, homework_id: int) -> HomeworkStudentReport:
    hw = await service.get_or_404(db, homework_id)
    stats = (await service.stats_for(db, [hw]))[hw.id]
    roster = await service.roster_rows(db, hw)
    return HomeworkStudentReport(
        homework=report_row(hw, stats),
        rows=[
            HomeworkStudentReportRow(
                student_id=r.student.id,
                admission_no=r.student.admission_no,
                full_name=r.student.full_name,
                roll_no=r.student.roll_no,
                state=r.state,
                submitted_at=r.submission.submitted_at if r.submission else None,
                is_late=bool(r.submission and r.submission.is_late),
                status=r.evaluation.status if r.evaluation else None,
                marks=r.evaluation.marks if r.evaluation else None,
                grade=r.evaluation.grade if r.evaluation else None,
                remarks=r.evaluation.remarks if r.evaluation else None,
            )
            for r in roster
        ],
    )


def student_csv_rows(report: HomeworkStudentReport) -> list[list[object]]:
    return [
        [
            r.admission_no, r.full_name, r.roll_no, r.state, r.submitted_at, r.is_late,
            r.status.value if r.status else None, r.marks, r.grade, r.remarks,
        ]
        for r in report.rows
    ]  # fmt: skip
