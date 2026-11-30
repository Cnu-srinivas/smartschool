"""Homework for Class 5-A and 9-A (past due, due soon, future), submissions, evaluations,
and daily assignments with and without teacher remarks.

Submissions with a past ``submitted_at`` cannot go through the portal service (it stamps
``now()``), so the backdated ones are written as ``HomeworkSubmission`` rows exactly as the
service builds them (one row per student, ``is_late`` = submitted after the due date,
revision 1) plus the same audit entry. Submissions made "today" use the portal service.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.modules.academics import service as academics_service
from app.modules.homework import common as hw_common
from app.modules.homework import daily_service, portal_service
from app.modules.homework import service as svc
from app.modules.homework.models import HomeworkEvaluationStatus, HomeworkSubmission
from app.modules.homework.schemas import (
    DailyAssignmentEvaluate,
    HomeworkCreate,
    HomeworkEvaluationItem,
    HomeworkEvaluationSave,
    PortalDailyAssignmentCreate,
    PortalSubmissionSave,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import (
    actor_for,
    admin_actor,
    clamp_to_year,
    current_year,
    has_user,
    pdf_bytes,
    queue,
    storage,
    student_login,
    upload,
)
from app.seeds.demo.extended._people import Pupil, demo_student_id, in_class, pupil_of, pupils

# (title, description, assign offset, due offset, max marks, allow late)
SLOTS = [
    (
        "Chapter review worksheet",
        "Answer all questions of the chapter-end exercise.",
        -16,
        -9,
        20,
        False,
    ),
    (
        "Project: real-life examples",
        "Collect five real-life examples and explain each in two lines.",
        -8,
        -3,
        10,
        True,
    ),
    ("Practice set", "Solve the practice set; show your working.", -2, 2, 25, True),
    (
        "Reading and notes",
        "Read the next chapter and write short notes (one page).",
        0,
        9,
        None,
        False,
    ),
]


async def seed_homework(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    year = await current_year(db, ctx)
    teacher = (
        await actor_for(db, ctx.user("demo.teacher").user_id)
        if has_user(ctx, "demo.teacher")
        else await admin_actor(db, ctx)
    )
    rows = await pupils(db, ctx)
    demo_sid = demo_student_id(ctx)
    targets: list[int] = []
    for key in (("Class 5", "A"), ("Class 9", "A")):
        if key in ctx.class_section_ids:
            targets.append(ctx.class_section_ids[key])
    demo_pupil = pupil_of(rows, demo_sid) if demo_sid else None
    if demo_pupil and demo_pupil.class_section_id not in targets:
        targets.append(demo_pupil.class_section_id)

    attachment = await svc.upload_attachment(
        db,
        storage(ctx),
        teacher,
        upload(
            "worksheet.pdf", pdf_bytes("Worksheet", ["Answer every question."]), "application/pdf"
        ),
    )
    counts = dict.fromkeys(
        ("homework", "submitted_on_time", "submitted_late", "missing", "graded", "pending_eval"), 0
    )
    for cs_id in targets:
        options = await hw_common.subject_options(db, year.id, cs_id)
        teachers = {
            r.subject_id: r.staff_id
            for r in await academics_service.class_timetable_entries(db, year.id, cs_id)
            if r.staff_id
        }
        cls = [p for p in rows if p.class_section_id == cs_id]
        if not options or not cls:
            continue
        for s_idx, subject in enumerate(options[:4]):
            for h_idx, (title, desc, a_off, d_off, marks, late) in enumerate(SLOTS):
                assign = clamp_to_year(ctx.today + timedelta(days=a_off - s_idx), year)
                due = clamp_to_year(ctx.today + timedelta(days=d_off + (s_idx % 2)), year)
                hw = await svc.create_homework(
                    db,
                    teacher,
                    year,
                    HomeworkCreate(
                        class_section_id=cs_id,
                        subject_id=subject.id,
                        staff_id=teachers.get(subject.id),
                        title=f"{subject.name}: {title}",
                        description=f"<p>{desc}</p>",
                        assign_date=assign,
                        due_date=due,
                        max_marks=Decimal(marks) if marks else None,
                        allow_late_submission=late,
                        attachment_file_ids=[attachment.file_id]
                        if (h_idx == 0 and s_idx == 0 and cs_id == targets[0])
                        else [],
                    ),
                    queue(ctx),
                )
                counts["homework"] += 1
                await _work_for(
                    db, ctx, teacher, hw.id, cls, assign, due, marks, h_idx, demo_sid, counts
                )
    await db.commit()
    counts.update(await _daily(db, ctx, teacher, year, rows, demo_sid))
    await db.commit()
    return counts


async def _work_for(
    db, ctx, teacher, hw_id, cls: list[Pupil], assign, due, marks, slot, demo_sid, counts
):
    """Submissions per slot: 0 = graded history, 1 = submitted, evaluation pending (some late),
    2 = due soon (some submitted today), 3 = future (nothing yet)."""
    if slot == 3:
        return
    submitted: list[Pupil] = []
    for i, pupil in enumerate(cls):
        is_demo = pupil.student_id == demo_sid
        if slot == 2:
            # demo.student leaves the due-soon homework open (to-do on the portal).
            if is_demo or i % 3:
                continue
            login = await student_login(db, pupil.student_id)
            if login is not None:
                await portal_service.submit(
                    db,
                    login,
                    pupil.student_id,
                    hw_id,
                    PortalSubmissionSave(message="Done, please check."),
                )
                counts["submitted_on_time"] += 1
                continue
            when, late = datetime.now(UTC), False
        else:
            # demo.student: on time for the graded slot; late or missing (alternating by
            # subject) for the slot awaiting evaluation.
            demo_miss = is_demo and slot == 1 and hw_id % 2 == 1
            if demo_miss or (not is_demo and i % 5 == 4):
                counts["missing"] += 1
                continue
            late = (is_demo and slot == 1) or (not is_demo and i % 7 == 3)
            day = due + timedelta(days=1) if late else max(assign, due - timedelta(days=1))
            if day > ctx.today:
                day = ctx.today
            when = datetime.combine(day, time(17, 30 - (i % 20)), tzinfo=UTC)
            late = day > due
        sub = HomeworkSubmission(
            homework_id=hw_id,
            student_id=pupil.student_id,
            enrollment_id=pupil.enrollment_id,
            message="Submitted in class."
            if i % 2
            else "Please find my work attached in the notebook.",
            submitted_at=when,
            is_late=late,
            revision=1,
            submitted_by_id=None,
        )
        db.add(sub)
        await db.flush()
        await audit.record(
            db,
            teacher,
            "submit",
            "homework_submission",
            sub.id,
            {"homework_id": hw_id, "student_id": pupil.student_id, "late": late, "source": "demo"},
        )
        counts["submitted_late" if late else "submitted_on_time"] += 1
        submitted.append(pupil)
    await db.commit()
    if slot == 0 and submitted:
        items = []
        for i, pupil in enumerate(submitted):
            ok = i % 6 != 5
            items.append(
                HomeworkEvaluationItem(
                    student_id=pupil.student_id,
                    status=HomeworkEvaluationStatus.COMPLETED
                    if ok
                    else HomeworkEvaluationStatus.INCOMPLETE,
                    marks=Decimal(max(1, (marks or 10) - (i % 6))) if ok else Decimal(0),
                    grade=("A", "A", "B", "B", "C", "D")[i % 6],
                    remarks="Neat work" if i % 3 == 0 else None,
                )
            )
        await svc.save_evaluations(
            db,
            teacher,
            hw_id,
            HomeworkEvaluationSave(
                evaluated_on=min(ctx.today, due + timedelta(days=2)), items=items
            ),
        )
        counts["graded"] += len(items)
    elif slot == 1:
        counts["pending_eval"] += len(submitted)


async def _daily(db, ctx, teacher, year, rows, demo_sid) -> dict[str, int]:
    """Daily assignments are written by students on the portal; teachers add remarks."""
    made = remarked = 0
    students = [p for p in rows if p.student_id == demo_sid]
    for p in in_class(rows, "Class 9", "A")[:6] + in_class(rows, "Class 5", "A")[:4]:
        if p not in students:
            students.append(p)
    for n, pupil in enumerate(students):
        login = await student_login(db, pupil.student_id, create=True, ctx=ctx)
        if login is None:
            continue
        subjects = await daily_service.portal_subjects(db, login, pupil.student_id, year)
        for k, subject in enumerate(subjects[:3]):
            day = clamp_to_year(ctx.today - timedelta(days=1 + k * 2 + n % 3), year)
            row = await daily_service.portal_create(
                db,
                login,
                pupil.student_id,
                year,
                PortalDailyAssignmentCreate(
                    subject_id=subject.id,
                    title=f"{subject.name} class work - {day.strftime('%d %b')}",
                    description="Completed the exercises done in class today.",
                    assignment_date=day,
                ),
            )
            made += 1
            if k != 1:  # leave one per student without a remark
                await daily_service.evaluate(
                    db,
                    teacher,
                    row.id,
                    DailyAssignmentEvaluate(
                        remark="Good effort. Revise question 3." if k else "Well done."
                    ),
                )
                remarked += 1
    return {"daily_assignments": made, "daily_with_remark": remarked}
