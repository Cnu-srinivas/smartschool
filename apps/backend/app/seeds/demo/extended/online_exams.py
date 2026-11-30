"""Online exams: a ~40-question bank and three exams (completed + published, open now,
upcoming). Attempts go through the portal attempt service as the students themselves.

The completed exam is run "now" (the portal refuses attempts outside the window) and then
moved into the past with ``update_exam``; the attempts' ``started_at``/``submitted_at`` are
shifted by the same amount (a model write) so the timeline stays consistent.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.online_exams import (
    attempt_service,
    exam_service,
    question_service,
    results_service,
)
from app.modules.online_exams.models import (
    OnlineExamAttempt,
    OnlineExamStudent,
    OnlineQuestionLevel,
    OnlineQuestionType,
)
from app.modules.online_exams.schemas import (
    OnlineEvaluationInput,
    OnlineExamCreate,
    OnlineExamItemsAdd,
    OnlineExamStudentsAssign,
    OnlineExamUpdate,
    OnlineQuestionCreate,
    OnlineQuestionOptionInput,
    PortalOnlineAnswerSave,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import (
    actor_for,
    admin_actor,
    current_year,
    has_user,
    queue,
    student_login,
)
from app.seeds.demo.extended._people import Pupil, demo_student_id, pupil_of, pupils

S, M, TF, D = (
    OnlineQuestionType.SINGLE_CHOICE,
    OnlineQuestionType.MULTIPLE_CHOICE,
    OnlineQuestionType.TRUE_FALSE,
    OnlineQuestionType.DESCRIPTIVE,
)
# subject -> [(type, question, options [(text, correct)] | TF answer | None)]
BANK: dict[str, list[tuple[OnlineQuestionType, str, object]]] = {
    "Mathematics": [
        (S, "What is 15% of 200?", [("20", False), ("30", True), ("15", False), ("35", False)]),
        (S, "The value of 3² + 4² is", [("25", True), ("49", False), ("12", False), ("7", False)]),
        (
            S,
            "Solve: 2x + 6 = 14",
            [("x = 3", False), ("x = 4", True), ("x = 5", False), ("x = 10", False)],
        ),
        (
            S,
            "A triangle's angles add up to",
            [("90°", False), ("180°", True), ("270°", False), ("360°", False)],
        ),
        (M, "Which numbers are prime?", [("2", True), ("9", False), ("11", True), ("15", False)]),
        (
            M,
            "Which are rational numbers?",
            [("1/2", True), ("0.75", True), ("√2", False), ("π", False)],
        ),
        (TF, "Every square is a rectangle.", True),
        (TF, "The square root of 81 is 8.", False),
        (D, "Explain, with an example, how to find the HCF of two numbers.", None),
        (D, "Prove that the sum of the angles of a quadrilateral is 360°.", None),
        (
            S,
            "The perimeter of a square of side 7 cm is",
            [("14 cm", False), ("21 cm", False), ("28 cm", True), ("49 cm", False)],
        ),
        (TF, "Zero is an even number.", True),
        (M, "Which are factors of 12?", [("3", True), ("4", True), ("5", False), ("6", True)]),
        (
            S,
            "(a + b)² equals",
            [("a² + b²", False), ("a² + 2ab + b²", True), ("2a + 2b", False), ("a² - b²", False)],
        ),
    ],
    "Science": [
        (
            S,
            "The powerhouse of the cell is the",
            [("Nucleus", False), ("Mitochondrion", True), ("Ribosome", False), ("Vacuole", False)],
        ),
        (
            S,
            "SI unit of force",
            [("Joule", False), ("Newton", True), ("Watt", False), ("Pascal", False)],
        ),
        (
            S,
            "Chemical formula of water",
            [("H2O", True), ("CO2", False), ("O2", False), ("NaCl", False)],
        ),
        (
            M,
            "Which are renewable energy sources?",
            [("Solar", True), ("Wind", True), ("Coal", False), ("Petroleum", False)],
        ),
        (
            M,
            "Which of these are metals?",
            [("Iron", True), ("Copper", True), ("Sulphur", False), ("Carbon", False)],
        ),
        (TF, "Sound travels faster than light.", False),
        (TF, "Plants release oxygen during photosynthesis.", True),
        (D, "Describe the water cycle in your own words.", None),
        (D, "Explain Newton's third law with two everyday examples.", None),
        (
            S,
            "Acceleration due to gravity on Earth is about",
            [("9.8 m/s²", True), ("98 m/s²", False), ("1.6 m/s²", False), ("0.98 m/s²", False)],
        ),
        (TF, "An atom's nucleus contains protons and neutrons.", True),
        (S, "pH of pure water is", [("7", True), ("0", False), ("14", False), ("5", False)]),
        (
            M,
            "Which are parts of a flower?",
            [("Petal", True), ("Stamen", True), ("Root", False), ("Pistil", True)],
        ),
    ],
    "English": [
        (
            S,
            "Choose the noun: 'The cat sleeps.'",
            [("The", False), ("cat", True), ("sleeps", False), ("none", False)],
        ),
        (
            S,
            "Past tense of 'go'",
            [("goed", False), ("went", True), ("gone", False), ("going", False)],
        ),
        (
            S,
            "Synonym of 'happy'",
            [("sad", False), ("joyful", True), ("angry", False), ("tired", False)],
        ),
        (
            M,
            "Which are adjectives?",
            [("beautiful", True), ("quickly", False), ("tall", True), ("run", False)],
        ),
        (TF, "'Their' and 'there' mean the same.", False),
        (TF, "A sentence must have a verb.", True),
        (D, "Write a short paragraph (80 words) about your favourite festival.", None),
        (D, "Write a formal letter to the principal asking for a day's leave.", None),
        (
            S,
            "Antonym of 'ancient'",
            [("old", False), ("modern", True), ("antique", False), ("aged", False)],
        ),
        (TF, "'An' is used before words starting with a vowel sound.", True),
        (
            S,
            "Which is a conjunction?",
            [("and", True), ("table", False), ("blue", False), ("slowly", False)],
        ),
        (D, "Summarise the story you read this week in five sentences.", None),
        (M, "Which are pronouns?", [("she", True), ("they", True), ("book", False), ("we", True)]),
    ],
}


async def seed_online_exams(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    year = await current_year(db, ctx)
    admin = await admin_actor(db, ctx)
    teacher = (
        await actor_for(db, ctx.user("demo.teacher").user_id)
        if has_user(ctx, "demo.teacher")
        else admin
    )
    rows = await pupils(db, ctx)
    demo_sid = demo_student_id(ctx)
    demo_pupil = pupil_of(rows, demo_sid) if demo_sid else None
    cs_id = (
        demo_pupil.class_section_id if demo_pupil else ctx.class_section_ids.get(("Class 9", "A"))
    )
    if cs_id is None:
        return {"questions": 0}
    cs_key = next((k for k, v in ctx.class_section_ids.items() if v == cs_id), ("Class 9", "A"))
    class_id = ctx.class_ids.get(cs_key[0])

    # --- Question bank ---------------------------------------------------------------------
    bank: dict[str, list[int]] = {}
    correct: dict[int, set[int]] = {}  # question id -> correct option ids
    counts = {"questions": 0}
    for subject, specs in BANK.items():
        subject_id = ctx.subject_ids.get(subject)
        if subject_id is None:
            continue
        for i, (qtype, text, spec) in enumerate(specs):
            data = OnlineQuestionCreate(
                subject_id=subject_id,
                class_id=class_id,
                question_type=qtype,
                level=(
                    OnlineQuestionLevel.LOW,
                    OnlineQuestionLevel.MEDIUM,
                    OnlineQuestionLevel.HIGH,
                )[i % 3],
                question_html=f"<p>{text}</p>",
                explanation_html="<p>See the chapter notes.</p>" if qtype is not D else None,
                word_limit=150 if qtype is D else None,
                options=[OnlineQuestionOptionInput(text=t, is_correct=c) for t, c in spec]  # type: ignore[union-attr]
                if isinstance(spec, list)
                else [],
                true_false_answer=spec if qtype is TF else None,  # type: ignore[arg-type]
            )
            read = await question_service.create_question(db, teacher, data)
            bank.setdefault(subject, []).append(read.id)
            correct[read.id] = {o.id for o in read.options if o.is_correct}
            counts["questions"] += 1
    if "Mathematics" not in bank or "Science" not in bank:
        return counts

    now = datetime.now(UTC).replace(microsecond=0)
    takers = [p for p in rows if p.class_section_id == cs_id]
    others = [p for p in takers if p.student_id != demo_sid]

    # --- 1. Completed exam (results published) ----------------------------------------------
    done = await exam_service.create_exam(
        db,
        teacher,
        year,
        OnlineExamCreate(
            title="Unit Test 1 - Mathematics (online)",
            instructions_html="<p>Answer every question. Each question carries 2 marks.</p>",
            starts_at=now - timedelta(minutes=30),
            ends_at=now + timedelta(hours=2),
            duration_minutes=45,
            passing_percent=Decimal("40"),
        ),
    )
    math_ids = bank["Mathematics"][:10]  # 8 objective + 2 descriptive
    await exam_service.add_items(
        db, teacher, done.id, OnlineExamItemsAdd(question_ids=math_ids, marks=Decimal("2"))
    )
    await exam_service.assign_students(
        db, teacher, done.id, OnlineExamStudentsAssign(class_section_ids=[cs_id])
    )
    await exam_service.set_published(db, teacher, done.id, True)
    # demo.student: all right (pass); others[0]: all wrong (fail); others[1] and others[2]: the
    # same answers (a tie); a few more with mixed answers.
    plan: list[tuple[Pupil, str]] = []
    if demo_pupil:
        plan.append((demo_pupil, "all"))
    if others:
        plan.append((others[0], "none"))
    plan += [(p, "tie") for p in others[1:3]]
    plan += [(p, "mixed") for p in others[3:8]]
    attempts = []
    for pupil, mode in plan:
        attempt_id = await _take(db, ctx, pupil, done.id, correct, mode)
        if attempt_id:
            attempts.append(attempt_id)
    # Mark every descriptive answer (2 per attempt).
    for attempt_id in attempts:
        detail = await attempt_service.attempt_detail(db, done.id, attempt_id)
        for item in detail.items:
            if item.question_type is D:
                await attempt_service.evaluate(
                    db,
                    teacher,
                    done.id,
                    attempt_id,
                    item.item_id,
                    OnlineEvaluationInput(
                        marks=Decimal("1.5"), remark="Good attempt; add a diagram."
                    ),
                )
    # Move the exam (and its attempts) one week back, then publish the results.
    shift = timedelta(days=7)
    await exam_service.update_exam(
        db,
        teacher,
        done.id,
        OnlineExamUpdate(
            starts_at=now - shift - timedelta(minutes=30), ends_at=now - shift + timedelta(hours=2)
        ),
    )
    await _shift_attempts(db, done.id, shift)
    await results_service.publish_results(db, teacher, done.id, queue=queue(ctx))
    counts["completed_exam_attempts"] = len(attempts)

    # --- 2. Open now: demo.student can take it; three classmates already submitted --------
    open_exam = await exam_service.create_exam(
        db,
        teacher,
        year,
        OnlineExamCreate(
            title="Weekly Science quiz (open now)",
            instructions_html="<p>You have 30 minutes once you start. One attempt only.</p>",
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=3),
            duration_minutes=30,
            passing_percent=Decimal("35"),
            negative_marking=True,
        ),
    )
    sci_ids = bank["Science"][:9]
    await exam_service.add_items(
        db,
        teacher,
        open_exam.id,
        OnlineExamItemsAdd(question_ids=sci_ids, marks=Decimal("2"), negative_marks=Decimal("0.5")),
    )
    await exam_service.assign_students(
        db, teacher, open_exam.id, OnlineExamStudentsAssign(class_section_ids=[cs_id])
    )
    await exam_service.set_published(db, teacher, open_exam.id, True)
    pending = 0
    for pupil in others[8:11] or others[:3]:
        if await _take(db, ctx, pupil, open_exam.id, correct, "mixed"):
            pending += 1
    counts["open_exam_pending_evaluation"] = pending

    # --- 3. Upcoming --------------------------------------------------------------------------
    upcoming_ids = bank.get("English", bank["Science"])[:10]
    upcoming = await exam_service.create_exam(
        db,
        teacher,
        year,
        OnlineExamCreate(
            title="Half-yearly English (online)",
            instructions_html="<p>Two attempts allowed; the best one counts.</p>",
            starts_at=now + timedelta(days=10),
            ends_at=now + timedelta(days=10, hours=3),
            duration_minutes=60,
            attempts_allowed=2,
            passing_percent=Decimal("33"),
            shuffle_questions=True,
            shuffle_options=True,
        ),
    )
    await exam_service.add_items(
        db, teacher, upcoming.id, OnlineExamItemsAdd(question_ids=upcoming_ids)
    )
    await exam_service.assign_students(
        db, teacher, upcoming.id, OnlineExamStudentsAssign(class_section_ids=[cs_id])
    )
    await exam_service.set_published(db, teacher, upcoming.id, True)
    counts["exams"] = 3
    ctx.refs["online_exams.open_exam_id"] = open_exam.id
    ctx.refs["online_exams.completed_exam_id"] = done.id
    await db.commit()
    return counts


async def _take(
    db, ctx, pupil: Pupil, exam_id: int, correct: dict[int, set[int]], mode: str
) -> int | None:
    login = await student_login(db, pupil.student_id, create=True, ctx=ctx)
    if login is None:
        return None
    paper, _ = await attempt_service.start_attempt(db, login, pupil.student_id, exam_id)
    question_of = await _item_questions(db, exam_id)
    for n, q in enumerate(paper.questions):
        qid = question_of[q.item_id]
        right = correct.get(qid, set())
        if q.question_type is D:
            data = PortalOnlineAnswerSave(
                answer_text="My answer: the key idea is explained step by step with an example."
            )
        else:
            wrong = [o.id for o in q.options if o.id not in right][:1]
            good = (
                mode == "all" or mode == "tie" or (mode == "mixed" and (n + pupil.student_id) % 3)
            )
            if mode == "tie" and n == 0:
                good = False  # both tie students miss the same first question
            chosen = sorted(right) if good else wrong
            data = PortalOnlineAnswerSave(selected_option_ids=chosen)
        await attempt_service.save_answer(
            db, login, pupil.student_id, exam_id, paper.attempt_id, q.item_id, data
        )
    await attempt_service.submit_attempt(db, login, pupil.student_id, exam_id, paper.attempt_id)
    return paper.attempt_id


async def _item_questions(db: AsyncSession, exam_id: int) -> dict[int, int]:
    from app.modules.online_exams.models import OnlineExamItem

    rows = await db.execute(
        select(OnlineExamItem.id, OnlineExamItem.question_id).where(
            OnlineExamItem.exam_id == exam_id
        )
    )
    return {row[0]: row[1] for row in rows.all()}


async def _shift_attempts(db: AsyncSession, exam_id: int, shift: timedelta) -> None:
    rows = await db.scalars(
        select(OnlineExamAttempt)
        .join(OnlineExamStudent, OnlineExamStudent.id == OnlineExamAttempt.exam_student_id)
        .where(OnlineExamStudent.exam_id == exam_id)
    )
    for attempt in rows.all():
        for field in ("started_at", "deadline_at", "submitted_at", "evaluated_at"):
            value = getattr(attempt, field, None)
            if value is not None:
                setattr(attempt, field, value - shift)
    await db.flush()
