"""Grading scales, exam groups, schedules, marks, ranks, publication and linked exams.

- "Scholastic Assessment" (marks): "Term 1" for Classes 5 and 9 (all marks entered, an absent
  and an exempt paper, a rank tie in 5-A, demo.student.weak failing Mathematics and Science,
  ranks generated, **published**) and "Term 2" (some papers done and marked, others still
  scheduled, **not published**); both are linked 40/60 for the consolidated result.
- "Class Tests (GPA)" (GPA on a 10-point scale): "Unit Test 1" for Class 9-A, published.
- A default admit-card and marksheet template.
"""

from __future__ import annotations

from datetime import date, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.exams import marks_service, results_service
from app.modules.exams import notifications as exam_notifications
from app.modules.exams import service as exams_service
from app.modules.exams.models import AbsentPolicy, ExamType, MarkStatus, RankMethod, TemplateKind
from app.modules.exams.schemas import (
    BandIn,
    ExamCreate,
    ExamGroupCreate,
    ExamStudentsAssign,
    ExamSubjectCreate,
    GradingScaleCreate,
    LinkIn,
    LinksUpdate,
    MarkIn,
    MarksSave,
    TemplateCreate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core import plan
from app.seeds.demo.core._common import (
    current_year,
    demo_actor,
    school_days,
    superadmin_actor,
    weekday_on_or_after,
)

EXAM_SECTIONS = [("Class 5", "A"), ("Class 5", "B"), ("Class 9", "A"), ("Class 9", "B")]
GPA_BANDS = [  # (min, max, grade, point)
    ("91.00", "100.00", "A1", "10.00"), ("81.00", "90.99", "A2", "9.00"),
    ("71.00", "80.99", "B1", "8.00"), ("61.00", "70.99", "B2", "7.00"),
    ("51.00", "60.99", "C1", "6.00"), ("41.00", "50.99", "C2", "5.00"),
    ("33.00", "40.99", "D", "4.00"), ("0.00", "32.99", "E", "0.00"),
]  # fmt: skip


def _max_marks(subject: str) -> Decimal:
    return (
        Decimal(50)
        if subject in ("Art", "Physical Education", "Computer Science")
        else (Decimal(100))
    )


def _pass(max_marks: Decimal) -> Decimal:
    return (max_marks * Decimal("0.33")).quantize(Decimal("1"))


async def _schedule(
    db: AsyncSession,
    actor: Any,
    ctx: DemoContext,
    exam_id: int,
    dates: list[date],
    *,
    rooms: bool = True,
) -> dict[tuple[tuple[str, str], str], int]:
    """One paper per subject per day (same timetable for both sections of a class)."""
    out: dict[tuple[tuple[str, str], str], int] = {}
    for cs in EXAM_SECTIONS:
        subjects = plan.class_subjects(cs[0])
        for order, subject in enumerate(subjects):
            max_marks = _max_marks(subject)
            row = await exams_service.create_subject(
                db,
                actor,
                exam_id,
                ExamSubjectCreate(
                    class_section_id=ctx.class_section_ids[cs],
                    subject_id=ctx.subject_ids[subject],
                    exam_date=dates[order % len(dates)],
                    start_time=time(9, 30),
                    duration_minutes=180 if max_marks == 100 else 90,
                    room=f"Hall {plan.class_number(cs[0])}{cs[1]}" if rooms else None,
                    max_marks=max_marks,
                    pass_marks=_pass(max_marks),
                    credit_hours=Decimal(4) if max_marks == 100 else Decimal(2),
                    sort_order=order,
                ),
            )
            out[(cs, subject)] = row.id
    return out


def _ability(rng: Any, ctx: DemoContext) -> dict[int, float]:
    """Stable 'ability' (expected percentage) per current student."""
    return {sid: rng.uniform(48, 94) for sid in ctx.student_ids}


async def _enter_marks(
    db: AsyncSession,
    ctx: DemoContext,
    actor: Any,
    exam_id: int,
    papers: dict[tuple[tuple[str, str], str], int],
    ability: dict[int, float],
    *,
    only: set[str] | None = None,
    specials: bool = False,
    teacher: Any = None,
    max_marks_override: Decimal | None = None,
) -> int:
    rng = ctx.rng
    weak = ctx.refs["student.weak"]
    tie: list[int] = ctx.refs.get("exam.tie_student_ids", [])
    saved = 0
    absent_done = exempt_done = False
    for (cs, subject), exam_subject_id in papers.items():
        if only is not None and subject not in only:
            continue
        rows = await exams_service.student_rows(db, exam_id, ctx.class_section_ids[cs])
        max_marks = max_marks_override or _max_marks(subject)
        tie_marks = Decimal(
            rng.randint(int(max_marks * Decimal("0.7")), int(max_marks * Decimal("0.85")))
        )
        entries: list[MarkIn] = []
        for es, enrollment, student in rows:
            if enrollment.class_section_id != ctx.class_section_ids[cs]:
                continue  # multi-class visitors are examined in their own class
            sid = student.id
            if specials and not absent_done and cs == ("Class 9", "B") and subject == "Hindi":
                absent_done = True
                entries.append(
                    MarkIn(
                        exam_student_id=es.id,
                        status=MarkStatus.ABSENT,
                        note="Absent (medical certificate submitted)",
                    )
                )
                ctx.refs["exam.absent_student_id"] = sid
                continue
            if (
                specials
                and not exempt_done
                and cs == ("Class 5", "B")
                and subject == "Physical Education"
            ):
                exempt_done = True
                entries.append(
                    MarkIn(
                        exam_student_id=es.id,
                        status=MarkStatus.EXEMPT,
                        note="Exempt: fractured arm",
                    )
                )
                ctx.refs["exam.exempt_student_id"] = sid
                continue
            if sid in tie:
                value = tie_marks
            elif sid == weak and subject in ("Mathematics", "Science"):
                value = Decimal(int(max_marks * Decimal(rng.randint(14, 26)) / 100))
            elif sid == weak:
                value = Decimal(int(max_marks * Decimal(rng.randint(36, 52)) / 100))
            else:
                pct = min(99.0, max(30.0, rng.gauss(ability.get(sid, 65), 8)))
                value = Decimal(int(max_marks * Decimal(str(round(pct, 2))) / 100))
            entries.append(MarkIn(exam_student_id=es.id, marks=value))
        if not entries:
            continue
        who = (
            teacher
            if teacher is not None and cs == ("Class 5", "A") and (subject == "English")
            else actor
        )
        result = await marks_service.save_marks(
            db, who, exam_id, exam_subject_id, MarksSave(entries=entries)
        )
        saved += result.saved
    return saved


async def seed_exams(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await superadmin_actor(db, ctx)
    teacher = await demo_actor(db, ctx, "demo.teacher")
    year = await current_year(db, ctx)
    rng = ctx.rng
    queue = ctx.refs.get("queue")

    scales = await exams_service.list_scales(db, _page())
    default_scale = scales.items[0].id
    gpa = await exams_service.create_scale(
        db,
        actor,
        GradingScaleCreate(
            name="CBSE 10-point GPA",
            description="Grade points 0-10 (A1..E), used by the class tests",
            bands=[
                BandIn(
                    min_percent=Decimal(a), max_percent=Decimal(b), grade=g, grade_point=Decimal(p)
                )
                for a, b, g, p in GPA_BANDS
            ],
        ),
    )
    main = await exams_service.create_group(
        db,
        actor,
        ExamGroupCreate(
            name="Scholastic Assessment",
            exam_type=ExamType.MARKS,
            grading_scale_id=default_scale,
            rank_method=RankMethod.COMPETITION,
            absent_policy=AbsentPolicy.FAIL,
            consolidated_pass_percent=Decimal(33),
            description="Term examinations; Term 1 (40%) + Term 2 (60%) = final result",
        ),
    )
    tests = await exams_service.create_group(
        db,
        actor,
        ExamGroupCreate(
            name="Class Tests (GPA)",
            exam_type=ExamType.GPA,
            grading_scale_id=gpa.id,
            rank_method=RankMethod.DENSE,
            absent_policy=AbsentPolicy.EXCLUDE,
        ),
    )
    ctx.refs["exam_group.Scholastic Assessment"] = main.id
    ctx.refs["exam_group.Class Tests (GPA)"] = tests.id
    term1 = await exams_service.create_exam(
        db,
        actor,
        year,
        ExamCreate(
            exam_group_id=main.id,
            name="Term 1",
            overall_pass_percent=Decimal(33),
            description="First term examination",
        ),
    )
    term2 = await exams_service.create_exam(
        db,
        actor,
        year,
        ExamCreate(
            exam_group_id=main.id,
            name="Term 2",
            overall_pass_percent=Decimal(33),
            description="Second term examination (in progress)",
        ),
    )
    unit = await exams_service.create_exam(
        db, actor, year, ExamCreate(exam_group_id=tests.id, name="Unit Test 1")
    )
    ctx.refs["exam.Term 1"] = term1.id
    ctx.refs["exam.Term 2"] = term2.id
    ctx.refs["exam.Unit Test 1"] = unit.id

    # Dates: Term 1 about six weeks ago, Term 2 started three days ago.
    t1_days = school_days(ctx.today - timedelta(days=40), 9)
    t2_start = school_days(ctx.today - timedelta(days=1), 3)
    t2_days = [*t2_start]
    day = ctx.today
    while len(t2_days) < 9:
        day = weekday_on_or_after(day + timedelta(days=1))
        t2_days.append(day)
    papers1 = await _schedule(db, actor, ctx, term1.id, t1_days)
    papers2 = await _schedule(db, actor, ctx, term2.id, t2_days)
    for exam_id in (term1.id, term2.id):
        for cs in EXAM_SECTIONS:
            await exams_service.assign_students(
                db, actor, exam_id, ExamStudentsAssign(class_section_id=ctx.class_section_ids[cs])
            )
    unit_papers: dict[tuple[tuple[str, str], str], int] = {}
    for order, subject in enumerate(("Mathematics", "Physics", "Chemistry")):
        row = await exams_service.create_subject(
            db,
            actor,
            unit.id,
            ExamSubjectCreate(
                class_section_id=ctx.class_section_ids[("Class 9", "A")],
                subject_id=ctx.subject_ids[subject],
                exam_date=school_days(ctx.today - timedelta(days=60), 3)[order],
                start_time=time(8, 0),
                duration_minutes=40,
                max_marks=Decimal(25),
                pass_marks=Decimal(8),
                credit_hours=Decimal(1),
                sort_order=order,
            ),
        )
        unit_papers[(("Class 9", "A"), subject)] = row.id
    await exams_service.assign_students(
        db,
        actor,
        unit.id,
        ExamStudentsAssign(class_section_id=ctx.class_section_ids[("Class 9", "A")]),
    )

    # A rank tie in 5-A: two ordinary students with identical marks in every paper.
    five_a = [
        s
        for s, _ in ctx.students_by_class_section[ctx.class_section_ids[("Class 5", "A")]]
        if s not in (ctx.refs["student"], ctx.refs["student.weak"])
    ]
    ctx.refs["exam.tie_student_ids"] = [five_a[0], five_a[1]]
    ability = _ability(rng, ctx)
    ability[ctx.refs["student"]] = 86.0
    marks = await _enter_marks(
        db, ctx, actor, term1.id, papers1, ability, specials=True, teacher=teacher
    )
    marks += await _enter_marks(
        db,
        ctx,
        actor,
        term2.id,
        papers2,
        ability,
        only={"English", "Mathematics", "Hindi"},
        teacher=teacher,
    )
    marks += await _enter_marks(
        db, ctx, actor, unit.id, unit_papers, ability, max_marks_override=Decimal(25)
    )

    for cs in EXAM_SECTIONS:
        await results_service.generate_ranks(db, actor, term1.id, ctx.class_section_ids[cs])
    await results_service.generate_ranks(
        db, actor, unit.id, ctx.class_section_ids[("Class 9", "A")]
    )
    for exam_id in (term1.id, unit.id):
        await results_service.set_published(db, actor, exam_id, published=True)
        await exam_notifications.notify_results_published(
            db,
            exam_id,
            queue=queue,
            actor_id=actor.id,  # type: ignore[arg-type]
        )
    await exams_service.update_links(
        db,
        actor,
        main.id,
        year,
        LinksUpdate(
            links=[
                LinkIn(exam_id=term1.id, weightage=Decimal(40)),
                LinkIn(exam_id=term2.id, weightage=Decimal(60)),
            ]
        ),
    )
    for kind, name in (
        (TemplateKind.ADMIT_CARD, "Standard admit card"),
        (TemplateKind.MARKSHEET, "Standard marksheet"),
    ):
        await exams_service.create_template(
            db,
            actor,
            TemplateCreate(
                kind=kind,
                name=name,
                heading="Green Valley Public School",
                subheading="Affiliated to the State Board (demo)",
                footer_text="This is a computer-generated document.",
                signature_left="Class Teacher",
                signature_middle="Exam Coordinator",
                signature_right="Principal",
                is_default=True,
            ),
        )
    return {
        "grading_scales": len(scales.items) + 1,
        "exam_groups": 2,
        "exams": 3,
        "papers": len(papers1) + len(papers2) + len(unit_papers),
        "marks": marks,
        "published": 2,
        "templates": 2,
    }


def _page() -> Any:
    from app.core.pagination import PageParams

    return PageParams(page=1, size=50)
