"""Step ``exams``: grading scales, mark divisions, exam groups, exams, links, schedule
(subjects), assigned students and marks (the legacy "exam group" module).

Structural differences handled here:

- Legacy ``exam_group_class_batch_exam_subjects`` has no class: a paper applies to every
  student of the exam. The rewrite schedules papers per class-section, so each legacy paper
  becomes one ``exam_subjects`` row per class-section of the exam's assigned students
  (legacy key ``"<paper id>:<new class_section id>"``). Exams without students keep no
  schedule (reported).
- ``grades`` are keyed by the legacy ``exam_type``; each type with grades becomes one grading
  scale. Legacy stores the upper bound in ``mark_from`` and the lower in ``mark_upto``; the
  bounds are normalised to ``min <= max``.
- The legacy exams table (``exams``/``exam_schedules``) and the online exam module are not
  migrated.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select

from smartschool_migration import convert as cv
from smartschool_migration.context import Context
from smartschool_migration.steps.common import (
    dedupe,
    existing_by_lower,
    map_aliases,
    pairs,
    upsert_rows,
)

STEP = "exams"
PLAN = [
    ("grades", "grading_scales + grading_bands", "one scale per legacy exam_type"),
    ("mark_divisions", "mark_divisions", ""),
    ("exam_groups", "exam_groups", "exam_type mapped (basic->marks, gpa->gpa, ...)"),
    ("exam_group_class_batch_exams", "exams", "per academic year"),
    ("exam_group_exam_connections", "exam_group_links", "weightage 0-100"),
    ("exam_group_class_batch_exam_subjects", "exam_subjects", "one per paper x class-section"),
    ("exam_group_class_batch_exam_students", "exam_students", "one per exam x enrollment"),
    ("exam_group_exam_results", "exam_marks", "present/absent/exempt"),
    ("exams, exam_schedules, onlineexam*", "-", "NOT migrated (legacy/online exam modules)"),
]

EXAM_TYPES = {
    "basic_system": "marks",
    "school_grade_system": "grade_only",
    "coll_grade_system": "gpa",
    "gpa": "gpa",
    "average_passing": "average",
}
HUNDRED = Decimal("100")


def _pct(value: Any) -> Decimal | None:
    dec = cv.decimal_or_none(value)
    if dec is None:
        return None
    return min(max(dec, Decimal("0")), HUNDRED)


async def run(ctx: Context) -> None:
    await _grading(ctx)
    await _divisions(ctx)
    await _groups(ctx)
    await _exams(ctx)
    await ctx.commit()
    await _students_and_papers(ctx)
    await ctx.commit()
    await _marks(ctx)
    await ctx.commit()


async def _grading(ctx: Context) -> None:
    from app.modules.exams.models import GradingBand, GradingScale

    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in ctx.legacy.all("grades"):
        by_type[cv.text(row.get("exam_type")) or "default"].append(row)
    existing = await existing_by_lower(ctx, GradingScale)
    items = [
        (
            etype,
            {
                "name": f"Legacy {etype}"[:100],
                "description": "Migrated from legacy grades",
                "is_active": True,
            },
        )
        for etype in sorted(by_type)
    ]
    scales = await ctx.upsert(
        "grading_scale", GradingScale, items, adopt=existing, adopt_key=lambda v: v["name"].lower()
    )
    for etype, rows in by_type.items():
        scale_id = scales[etype]
        await ctx.session.execute(
            delete(GradingBand).where(GradingBand.grading_scale_id == scale_id)
        )
        seen: set[Decimal] = set()
        for row in rows:
            a, b = _pct(row.get("mark_from")), _pct(row.get("mark_upto"))
            name = cv.text(row.get("name"), 10)
            if a is None or b is None or not name:
                ctx.skip("grading_band", "grades", row["id"], "invalid_row", "Missing bounds/name")
                continue
            low, high = min(a, b), max(a, b)
            if low in seen:
                ctx.skip(
                    "grading_band",
                    "grades",
                    row["id"],
                    "duplicate_band",
                    "Another grade starts at the same percentage",
                )
                continue
            seen.add(low)
            point = cv.decimal_or_none(row.get("point"))
            ctx.session.add(
                GradingBand(
                    grading_scale_id=scale_id,
                    min_percent=low,
                    max_percent=high,
                    grade=name,
                    grade_point=point if point is not None and abs(point) < 100 else None,
                    remark=cv.text(row.get("description"), 100),
                )
            )
            ctx.count("grading_band", "inserted")
    await ctx.session.flush()


async def _divisions(ctx: Context) -> None:
    from app.modules.exams.models import MarkDivision

    items = []
    for row in ctx.legacy.all("mark_divisions"):
        a, b = _pct(row.get("percentage_from")), _pct(row.get("percentage_to"))
        name = cv.text(row.get("name"), 50)
        if a is None or b is None or not name:
            ctx.skip("mark_division", "mark_divisions", row["id"], "invalid_row", "Missing data")
            continue
        items.append(
            (row["id"], {"name": name, "min_percent": min(a, b), "max_percent": max(a, b)})
        )
    await ctx.upsert("mark_division", MarkDivision, items)


async def _groups(ctx: Context) -> None:
    from app.modules.exams.models import ExamGroup

    items = []
    for row in ctx.legacy.all("exam_groups"):
        name = cv.text(row.get("name"), 100)
        if not name:
            ctx.skip("exam_group", "exam_groups", row["id"], "missing_name", "Empty name")
            continue
        legacy_type = cv.text(row.get("exam_type")) or "basic_system"
        exam_type = EXAM_TYPES.get(legacy_type)
        if exam_type is None:
            ctx.warn(
                "exam_group",
                "exam_groups",
                row["id"],
                "exam_type_defaulted",
                f"Unknown exam type '{legacy_type}'; using marks",
            )
            exam_type = "marks"
        items.append(
            (
                row["id"],
                {
                    "name": name,
                    "exam_type": exam_type,
                    "grading_scale_id": await ctx.idmap.get("grading_scale", legacy_type),
                    "rank_method": "competition",
                    "absent_policy": "fail",
                    "description": cv.text(row.get("description")),
                    "is_active": bool(cv.int_or_none(row.get("is_active"))),
                },
            )
        )
    unique, aliases = dedupe(
        ctx, "exam_group", "exam_groups", items, lambda v: v["name"].lower(), "exam group name"
    )
    existing = await existing_by_lower(ctx, ExamGroup)
    await ctx.upsert(
        "exam_group", ExamGroup, unique, adopt=existing, adopt_key=lambda v: v["name"].lower()
    )
    await map_aliases(ctx, "exam_group", aliases)


async def _exams(ctx: Context) -> None:
    from app.modules.exams.models import Exam, ExamGroupLink

    items = []
    for row in ctx.legacy.all("exam_group_class_batch_exams"):
        group = await ctx.idmap.get("exam_group", row.get("exam_group_id"))
        year = await ctx.idmap.get("academic_year", row.get("session_id"))
        name = cv.text(row.get("exam"), 100)
        if group is None or year is None or not name:
            ctx.skip(
                "exam",
                "exam_group_class_batch_exams",
                row["id"],
                "missing_parent",
                "Exam group or session not migrated, or empty name",
            )
            continue
        ranked = bool(cv.int_or_none(row.get("is_rank_generated")))
        items.append(
            (
                row["id"],
                {
                    "exam_group_id": group,
                    "academic_year_id": year,
                    "name": name,
                    "description": cv.text(row.get("description")),
                    "overall_pass_percent": _pct(row.get("passing_percentage")),
                    "use_exam_roll_no": bool(cv.int_or_none(row.get("use_exam_roll_no"))),
                    "is_published": bool(cv.int_or_none(row.get("is_publish"))),
                    "ranks_generated_at": cv.naive_local_to_utc(row.get("updated_at"), ctx.tz)
                    if ranked
                    else None,
                    "is_active": True,
                },
            )
        )
    key = lambda v: f"{v['exam_group_id']}:{v['academic_year_id']}:{v['name'].lower()}"  # noqa: E731
    unique, aliases = dedupe(ctx, "exam", "exam_group_class_batch_exams", items, key, "exam name")
    live = await ctx.session.execute(
        select(Exam.exam_group_id, Exam.academic_year_id, Exam.name, Exam.id).where(
            Exam.deleted_at.is_(None)
        )
    )
    existing = {f"{g}:{y}:{n.lower()}": int(i) for g, y, n, i in live}
    await ctx.upsert("exam", Exam, unique, adopt=existing, adopt_key=key)
    await map_aliases(ctx, "exam", aliases)

    links = []
    seen: set[str] = set()
    for row in ctx.legacy.all("exam_group_exam_connections"):
        group = await ctx.idmap.get("exam_group", row.get("exam_group_id"))
        exam = await ctx.idmap.get("exam", row.get("exam_group_class_batch_exams_id"))
        weight = cv.decimal_or_none(row.get("exam_weightage"))
        if group is None or exam is None or weight is None or not (0 < weight <= HUNDRED):
            ctx.skip(
                "exam_group_link",
                "exam_group_exam_connections",
                row["id"],
                "invalid_row",
                "Exam/group not migrated or weightage outside 0-100",
            )
            continue
        if f"{group}:{exam}" in seen:
            continue
        seen.add(f"{group}:{exam}")
        links.append((row["id"], {"exam_group_id": group, "exam_id": exam, "weightage": weight}))
    have = {
        f"{g}:{e}": int(i)
        for g, e, i in await ctx.session.execute(
            select(ExamGroupLink.exam_group_id, ExamGroupLink.exam_id, ExamGroupLink.id)
        )
    }
    await ctx.upsert(
        "exam_group_link",
        ExamGroupLink,
        links,
        adopt=have,
        adopt_key=lambda v: f"{v['exam_group_id']}:{v['exam_id']}",
    )


async def _students_and_papers(ctx: Context) -> None:
    from app.modules.core_students.models import Enrollment
    from app.modules.exams.models import ExamStudent, ExamSubject

    cs_of = await pairs(ctx, select(Enrollment.id, Enrollment.class_section_id))
    students = []
    sections: dict[int, set[int]] = defaultdict(set)  # legacy exam id -> new class-section ids
    seen: dict[str, Any] = {}
    aliases: dict[str, str] = {}
    for row in ctx.legacy.all("exam_group_class_batch_exam_students"):
        exam = await ctx.idmap.get("exam", row.get("exam_group_class_batch_exam_id"))
        enrollment = await ctx.idmap.get("enrollment", row.get("student_session_id"))
        if exam is None or enrollment is None or enrollment not in cs_of:
            ctx.skip(
                "exam_student",
                "exam_group_class_batch_exam_students",
                row["id"],
                "missing_parent",
                "Exam or enrolment not migrated",
            )
            continue
        sections[int(row["exam_group_class_batch_exam_id"])].add(cs_of[enrollment])
        key = f"{exam}:{enrollment}"
        if key in seen:
            aliases[str(row["id"])] = str(seen[key])
            continue
        seen[key] = row["id"]
        roll = cv.int_or_none(row.get("roll_no"))
        rank = cv.int_or_none(row.get("rank"))
        students.append(
            (
                row["id"],
                {
                    "exam_id": exam,
                    "enrollment_id": enrollment,
                    "exam_roll_no": str(roll) if roll else None,
                    "teacher_remark": cv.text(row.get("teacher_remark")),
                    "rank": rank if rank and rank > 0 else None,
                },
            )
        )
    have = {
        f"{e}:{n}": int(i)
        for e, n, i in await ctx.session.execute(
            select(ExamStudent.exam_id, ExamStudent.enrollment_id, ExamStudent.id)
        )
    }
    await ctx.upsert(
        "exam_student",
        ExamStudent,
        students,
        adopt=have,
        adopt_key=lambda v: f"{v['exam_id']}:{v['enrollment_id']}",
    )
    await map_aliases(ctx, "exam_student", aliases)

    papers = []
    paper_seen: dict[str, str] = {}
    paper_alias: dict[str, str] = {}
    for row in ctx.legacy.all("exam_group_class_batch_exam_subjects"):
        legacy_exam = int(row.get("exam_group_class_batch_exams_id") or 0)
        exam = await ctx.idmap.get("exam", legacy_exam)
        subject = await ctx.idmap.get("subject", row.get("subject_id"))
        max_marks = cv.decimal_or_none(row.get("max_marks"))
        if exam is None or subject is None:
            ctx.skip(
                "exam_subject",
                "exam_group_class_batch_exam_subjects",
                row["id"],
                "missing_parent",
                "Exam or subject not migrated",
            )
            continue
        if max_marks is None or max_marks <= 0 or max_marks >= Decimal("10000"):
            ctx.skip(
                "exam_subject",
                "exam_group_class_batch_exam_subjects",
                row["id"],
                "invalid_max_marks",
                "Max marks must be between 0 and 9999.99",
            )
            continue
        pass_marks = cv.decimal_or_none(row.get("min_marks")) or Decimal("0")
        if pass_marks < 0 or pass_marks > max_marks:
            ctx.warn(
                "exam_subject",
                "exam_group_class_batch_exam_subjects",
                row["id"],
                "pass_marks_clamped",
                "Pass marks outside 0..max; clamped",
            )
            pass_marks = min(max(pass_marks, Decimal("0")), max_marks)
        credit = cv.decimal_or_none(row.get("credit_hours")) or Decimal("0")
        duration = cv.int_or_none(cv.text(row.get("duration")))
        if not sections.get(legacy_exam):
            ctx.skip(
                "exam_subject",
                "exam_group_class_batch_exam_subjects",
                row["id"],
                "no_students",
                "Exam has no assigned students: class unknown",
            )
            continue
        for cs in sorted(sections[legacy_exam]):
            natural = f"{exam}:{cs}:{subject}"
            legacy_key = f"{row['id']}:{cs}"
            if natural in paper_seen:
                paper_alias[legacy_key] = paper_seen[natural]
                continue
            paper_seen[natural] = legacy_key
            papers.append(
                (
                    legacy_key,
                    {
                        "exam_id": exam,
                        "class_section_id": cs,
                        "subject_id": subject,
                        "exam_date": cv.to_date(row.get("date_from")),
                        "start_time": cv.to_time(row.get("time_from")),
                        "duration_minutes": duration if duration and duration > 0 else None,
                        "room": cv.text(row.get("room_no"), 50),
                        "max_marks": max_marks,
                        "pass_marks": pass_marks,
                        "credit_hours": credit if Decimal("0") <= credit < 100 else Decimal("0"),
                    },
                )
            )
    have_papers = {
        f"{e}:{c}:{s}": int(i)
        for e, c, s, i in await ctx.session.execute(
            select(
                ExamSubject.exam_id,
                ExamSubject.class_section_id,
                ExamSubject.subject_id,
                ExamSubject.id,
            )
        )
    }
    await ctx.upsert(
        "exam_subject",
        ExamSubject,
        papers,
        adopt=have_papers,
        adopt_key=lambda v: f"{v['exam_id']}:{v['class_section_id']}:{v['subject_id']}",
    )
    await map_aliases(ctx, "exam_subject", paper_alias)


async def _marks(ctx: Context) -> None:
    from app.modules.core_students.models import Enrollment
    from app.modules.exams.models import ExamMark, ExamStudent, ExamSubject

    cs_of_student = await pairs(
        ctx,
        select(ExamStudent.id, Enrollment.class_section_id).join(
            Enrollment, Enrollment.id == ExamStudent.enrollment_id
        ),
    )
    max_of = await pairs(ctx, select(ExamSubject.id, ExamSubject.max_marks))
    students = await ctx.idmap.load("exam_student")
    papers = await ctx.idmap.load("exam_subject")
    cols = [
        "id",
        "exam_group_class_batch_exam_student_id",
        "exam_group_class_batch_exam_subject_id",
        "attendence",
        "get_marks",
        "note",
    ]
    total = 0
    for batch in ctx.legacy.batches("exam_group_exam_results", ctx.batch_size, cols):
        rows: dict[tuple[int, int], dict[str, Any]] = {}
        for r in batch:
            student = students.get(str(r.get("exam_group_class_batch_exam_student_id")))
            cs = cs_of_student.get(student) if student else None
            paper = papers.get(f"{r.get('exam_group_class_batch_exam_subject_id')}:{cs}")
            if student is None or paper is None:
                ctx.skip(
                    "exam_mark",
                    "exam_group_exam_results",
                    r["id"],
                    "missing_parent",
                    "Exam student or paper not migrated",
                )
                continue
            att = (cv.text(r.get("attendence")) or "present").lower()
            marks = cv.decimal_or_none(r.get("get_marks"))
            if att.startswith("abs"):
                status, marks = "absent", None
            elif att.startswith("exe") or att.startswith("exm"):
                status, marks = "exempt", None
            else:
                status = "present"
                if marks is None or marks < 0:
                    ctx.skip(
                        "exam_mark",
                        "exam_group_exam_results",
                        r["id"],
                        "invalid_marks",
                        "Present without valid marks",
                    )
                    continue
                if marks > (max_of.get(paper) or marks):
                    ctx.warn(
                        "exam_mark",
                        "exam_group_exam_results",
                        r["id"],
                        "above_max",
                        "Marks above the paper's maximum (kept)",
                    )
            rows[(student, paper)] = {
                "exam_student_id": student,
                "exam_subject_id": paper,
                "status": status,
                "marks": marks,
                "note": cv.text(r.get("note"), 255),
                "entered_by_user_id": None,
            }
        await upsert_rows(
            ctx,
            ExamMark.__table__,
            list(rows.values()),
            ["exam_student_id", "exam_subject_id"],
            ["status", "marks", "note"],
        )
        ctx.count("exam_mark", "upserted", len(rows))
        await ctx.commit()
        total += len(batch)
        ctx.say(f"exam marks: {total}")
