"""Online exams: CRUD, questions with marks, student assignment and (un)publishing.

Rules (legacy ``admin/Onlineexam.php`` gaps fixed, docs/22 §11.4):
- the window is validated (``starts_at < ends_at``) and the duration must fit in it;
- the passing percentage is 0..100; negative marks never exceed an item's marks;
- once an exam has attempts its questions/marks and its negative-marking switch are frozen,
  students with attempts cannot be removed and the exam cannot be deleted or unpublished;
- once results are published the exam is read-only (unpublish the results first);
- an exam can be published only with at least one question and one assigned student.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import delete_or_conflict
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student
from app.modules.online_exams.common import (
    clean_html,
    exam_counters,
    exam_has_attempts,
    exam_items,
    exam_read,
    get_exam_or_404,
    now,
    read_exam,
    subject_names,
)
from app.modules.online_exams.models import (
    OnlineExam,
    OnlineExamAttempt,
    OnlineExamItem,
    OnlineExamQuestion,
    OnlineExamStudent,
)
from app.modules.online_exams.schemas import (
    OnlineExamAssignResult,
    OnlineExamCreate,
    OnlineExamItemRead,
    OnlineExamItemsAdd,
    OnlineExamItemUpdate,
    OnlineExamLookup,
    OnlineExamRead,
    OnlineExamStatus,
    OnlineExamStudentRead,
    OnlineExamStudentsAssign,
    OnlineExamUpdate,
    OnlineQuestionBrief,
)
from app.modules.online_exams.scoring import q2

SORTABLE = {
    "title": OnlineExam.title,
    "starts_at": OnlineExam.starts_at,
    "ends_at": OnlineExam.ends_at,
    "created_at": OnlineExam.created_at,
}
FIELDS = (
    "title", "starts_at", "ends_at", "duration_minutes", "attempts_allowed", "passing_percent",
    "negative_marking", "shuffle_questions", "shuffle_options", "is_published",
)  # fmt: skip


REQUIRED_ON_UPDATE = (
    "title", "starts_at", "ends_at", "duration_minutes", "attempts_allowed", "passing_percent",
    "negative_marking", "shuffle_questions", "shuffle_options",
)  # fmt: skip


def _check_window(starts_at: datetime, ends_at: datetime, duration_minutes: int) -> None:
    if ends_at <= starts_at:
        raise ValidationFailed(
            "The exam must end after it starts",
            code="invalid_window",
            details=[{"loc": ["body", "ends_at"], "msg": "must be after starts_at"}],
        )
    window_minutes = (ends_at - starts_at).total_seconds() / 60
    if duration_minutes > window_minutes:
        raise ValidationFailed(
            "The duration is longer than the exam window",
            code="duration_exceeds_window",
            details=[{"loc": ["body", "duration_minutes"], "msg": "longer than the window"}],
        )


def _ensure_editable(exam: OnlineExam) -> None:
    if exam.results_published_at is not None:
        raise Conflict(
            "Results are published; unpublish them before changing the exam",
            code="results_published",
        )


# --- Exams --------------------------------------------------------------------------------------


def _list_stmt(year_id: int, search: str | None, status: OnlineExamStatus | None) -> Select[Any]:
    stmt = select(OnlineExam).where(
        OnlineExam.deleted_at.is_(None), OnlineExam.academic_year_id == year_id
    )
    if search:
        stmt = stmt.where(OnlineExam.title.ilike(like_pattern(search), escape="\\"))
    at = now()
    if status is OnlineExamStatus.DRAFT:
        stmt = stmt.where(
            OnlineExam.is_published.is_(False), OnlineExam.results_published_at.is_(None)
        )
    elif status is OnlineExamStatus.SCHEDULED:
        stmt = stmt.where(OnlineExam.is_published.is_(True), OnlineExam.starts_at > at)
    elif status is OnlineExamStatus.OPEN:
        stmt = stmt.where(
            OnlineExam.is_published.is_(True), OnlineExam.starts_at <= at, OnlineExam.ends_at > at
        )
    elif status is OnlineExamStatus.CLOSED:
        stmt = stmt.where(
            OnlineExam.is_published.is_(True),
            OnlineExam.ends_at <= at,
            OnlineExam.results_published_at.is_(None),
        )
    elif status is OnlineExamStatus.RESULTS_PUBLISHED:
        stmt = stmt.where(OnlineExam.results_published_at.is_not(None))
    return stmt


async def list_exams(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    status: OnlineExamStatus | None = None,
) -> Page[OnlineExamRead]:
    stmt = apply_sort(
        _list_stmt(year.id, params.search, status),
        params.sort or "-starts_at",
        SORTABLE,
        [OnlineExam.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    counters = await exam_counters(db, [e.id for e in rows])
    at = now()
    return Page[OnlineExamRead](
        items=[exam_read(e, counters, at) for e in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def exam_options(db: AsyncSession, year: AcademicYear) -> list[OnlineExamLookup]:
    rows = await db.execute(
        select(OnlineExam.id, OnlineExam.title)
        .where(OnlineExam.deleted_at.is_(None), OnlineExam.academic_year_id == year.id)
        .order_by(OnlineExam.starts_at.desc(), OnlineExam.id.desc())
        .limit(500)
    )
    return [OnlineExamLookup(id=r.id, name=r.title) for r in rows]


async def get_exam(db: AsyncSession, exam_id: int) -> OnlineExamRead:
    return await read_exam(db, await get_exam_or_404(db, exam_id))


async def create_exam(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, data: OnlineExamCreate
) -> OnlineExamRead:
    exam = OnlineExam(
        academic_year_id=year.id,
        title=data.title,
        instructions_html=clean_html(data.instructions_html, field="instructions_html"),
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        duration_minutes=data.duration_minutes,
        attempts_allowed=data.attempts_allowed,
        passing_percent=q2(data.passing_percent),
        negative_marking=data.negative_marking,
        shuffle_questions=data.shuffle_questions,
        shuffle_options=data.shuffle_options,
        is_published=False,
        created_by_id=actor.id,
    )
    _check_window(exam.starts_at, exam.ends_at, exam.duration_minutes)
    db.add(exam)
    await db.flush()
    await audit.record(db, actor, "create", "online_exam", exam.id, audit.snapshot(exam, FIELDS))
    await db.commit()
    return await read_exam(db, exam)


async def update_exam(
    db: AsyncSession, actor: CurrentUser, exam_id: int, data: OnlineExamUpdate
) -> OnlineExamRead:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    _ensure_editable(exam)
    changes = data.model_dump(exclude_unset=True)
    for key in REQUIRED_ON_UPDATE:
        if key in changes and changes[key] is None:
            raise ValidationFailed(
                f"{key} cannot be empty", details=[{"loc": ["body", key], "msg": "required"}]
            )
    if (
        "negative_marking" in changes
        and changes["negative_marking"] != exam.negative_marking
        and await exam_has_attempts(db, exam.id)
    ):
        raise Conflict(
            "Negative marking cannot change once students have attempted the exam",
            code="exam_has_attempts",
        )
    _check_window(
        changes.get("starts_at", exam.starts_at),
        changes.get("ends_at", exam.ends_at),
        changes.get("duration_minutes", exam.duration_minutes),
    )
    instructions = (
        clean_html(changes["instructions_html"], field="instructions_html")
        if "instructions_html" in changes
        else exam.instructions_html
    )
    before = audit.snapshot(exam, FIELDS)
    for key, value in changes.items():
        if key == "instructions_html":
            exam.instructions_html = instructions
        elif key == "passing_percent":
            exam.passing_percent = q2(value)
        else:
            setattr(exam, key, value)
    await db.flush()
    diff = audit.diff(before, audit.snapshot(exam, FIELDS))
    if "instructions_html" in changes:
        diff["instructions_html"] = {"changed": True}
    await audit.record(db, actor, "update", "online_exam", exam.id, diff)
    await db.commit()
    return await read_exam(db, exam)


async def delete_exam(db: AsyncSession, actor: CurrentUser, exam_id: int) -> None:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    if await exam_has_attempts(db, exam.id):
        raise Conflict(
            "Students have attempted this exam; it cannot be deleted", code="exam_has_attempts"
        )
    exam.soft_delete()
    await audit.record(db, actor, "delete", "online_exam", exam.id, {"title": exam.title})
    await db.commit()


async def set_published(
    db: AsyncSession, actor: CurrentUser, exam_id: int, published: bool
) -> OnlineExamRead:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    _ensure_editable(exam)
    if published == exam.is_published:
        return await read_exam(db, exam)
    counters = await exam_counters(db, [exam.id])
    if published:
        missing = []
        if not counters.questions.get(exam.id):
            missing.append("questions")
        if not counters.students.get(exam.id):
            missing.append("students")
        if missing:
            raise Conflict(
                "Add questions and assign students before publishing",
                code="exam_incomplete",
                details={"missing": missing},
            )
    elif counters.attempts.get(exam.id):
        raise Conflict(
            "Students have attempted this exam; it cannot be unpublished",
            code="exam_has_attempts",
        )
    exam.is_published = published
    await audit.record(db, actor, "publish" if published else "unpublish", "online_exam", exam.id)
    await db.commit()
    return await read_exam(db, exam)


# --- Items (questions in an exam) ---------------------------------------------------------------


async def _items_read(db: AsyncSession, items: list[OnlineExamItem]) -> list[OnlineExamItemRead]:
    subjects = await subject_names(db, (i.question.subject_id for i in items))
    return [
        OnlineExamItemRead(
            id=i.id,
            question_id=i.question_id,
            marks=i.marks,
            negative_marks=i.negative_marks,
            sort_order=i.sort_order,
            question=OnlineQuestionBrief(
                id=i.question.id,
                question_type=i.question.question_type,
                level=i.question.level,
                question_html=i.question.question_html,
                subject_name=subjects.get(i.question.subject_id),
            ),
        )
        for i in items
    ]


async def list_items(db: AsyncSession, exam_id: int) -> list[OnlineExamItemRead]:
    await get_exam_or_404(db, exam_id)
    return await _items_read(db, await exam_items(db, exam_id))


async def _ensure_items_editable(db: AsyncSession, exam: OnlineExam) -> None:
    _ensure_editable(exam)
    if await exam_has_attempts(db, exam.id):
        raise Conflict(
            "Students have attempted this exam; its questions and marks are frozen",
            code="exam_has_attempts",
        )


async def add_items(
    db: AsyncSession, actor: CurrentUser, exam_id: int, data: OnlineExamItemsAdd
) -> list[OnlineExamItemRead]:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    await _ensure_items_editable(db, exam)
    wanted = list(dict.fromkeys(data.question_ids))
    found = set(
        (
            await db.execute(
                select(OnlineExamQuestion.id).where(
                    OnlineExamQuestion.id.in_(wanted), OnlineExamQuestion.deleted_at.is_(None)
                )
            )
        ).scalars()
    )
    unknown = [q for q in wanted if q not in found]
    if unknown:
        raise ValidationFailed(
            "Unknown questions",
            details=[{"loc": ["body", "question_ids"], "msg": f"not found: {unknown}"}],
        )
    existing = set(
        (
            await db.execute(
                select(OnlineExamItem.question_id).where(OnlineExamItem.exam_id == exam.id)
            )
        ).scalars()
    )
    position = (
        await db.execute(
            select(func.coalesce(func.max(OnlineExamItem.sort_order), -1)).where(
                OnlineExamItem.exam_id == exam.id
            )
        )
    ).scalar_one()
    added = []
    for question_id in wanted:
        if question_id in existing:
            continue
        position += 1
        db.add(
            OnlineExamItem(
                exam_id=exam.id,
                question_id=question_id,
                marks=q2(data.marks),
                negative_marks=q2(data.negative_marks),
                sort_order=position,
            )
        )
        added.append(question_id)
    await db.flush()
    await audit.record(
        db,
        actor,
        "add_questions",
        "online_exam",
        exam.id,
        {"question_ids": added, "marks": data.marks, "negative_marks": data.negative_marks},
    )
    await db.commit()
    return await _items_read(db, await exam_items(db, exam.id))


async def _get_item(db: AsyncSession, exam_id: int, item_id: int) -> OnlineExamItem:
    item = await db.get(OnlineExamItem, item_id)
    if item is None or item.exam_id != exam_id:
        raise NotFound("Exam question not found")
    return item


async def update_item(
    db: AsyncSession, actor: CurrentUser, exam_id: int, item_id: int, data: OnlineExamItemUpdate
) -> list[OnlineExamItemRead]:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    item = await _get_item(db, exam.id, item_id)
    changes = data.model_dump(exclude_unset=True)
    marks_change = any(k in changes for k in ("marks", "negative_marks"))
    if marks_change:
        await _ensure_items_editable(db, exam)
    else:
        _ensure_editable(exam)
    before = audit.snapshot(item, ["marks", "negative_marks", "sort_order"])
    for key, value in changes.items():
        if value is None:
            raise ValidationFailed(
                f"{key} cannot be empty", details=[{"loc": ["body", key], "msg": "required"}]
            )
    marks = q2(changes.get("marks", item.marks))
    negative = q2(changes.get("negative_marks", item.negative_marks))
    if marks <= 0:
        raise ValidationFailed(
            "Marks must be greater than zero",
            details=[{"loc": ["body", "marks"], "msg": "must be > 0"}],
        )
    if negative > marks:
        raise ValidationFailed(
            "Negative marks cannot exceed the question's marks",
            details=[{"loc": ["body", "negative_marks"], "msg": "exceeds marks"}],
        )
    item.marks, item.negative_marks = marks, negative
    if "sort_order" in changes:
        item.sort_order = changes["sort_order"]
    await db.flush()
    await audit.record(
        db,
        actor,
        "update_question",
        "online_exam",
        exam.id,
        {"item_id": item.id, **audit.diff(before, audit.snapshot(item, before))},
    )
    await db.commit()
    return await _items_read(db, await exam_items(db, exam.id))


async def remove_item(db: AsyncSession, actor: CurrentUser, exam_id: int, item_id: int) -> None:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    item = await _get_item(db, exam.id, item_id)
    await _ensure_items_editable(db, exam)
    question_id = item.question_id
    await delete_or_conflict(db, item, "This question has answers and cannot be removed")
    await audit.record(
        db, actor, "remove_question", "online_exam", exam.id, {"question_id": question_id}
    )
    await db.commit()


# --- Students -----------------------------------------------------------------------------------


async def assign_students(
    db: AsyncSession, actor: CurrentUser, exam_id: int, data: OnlineExamStudentsAssign
) -> OnlineExamAssignResult:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    _ensure_editable(exam)
    enrollment_ids: set[int] = set()
    if data.class_section_ids:
        rows = await db.execute(
            select(Enrollment.id)
            .join(Student, Student.id == Enrollment.student_id)
            .where(
                Enrollment.academic_year_id == exam.academic_year_id,
                Enrollment.class_section_id.in_(data.class_section_ids),
                Enrollment.status == EnrollmentStatus.ACTIVE,
                Student.deleted_at.is_(None),
                Student.is_active.is_(True),
            )
        )
        enrollment_ids.update(rows.scalars())
    if data.enrollment_ids:
        wanted = set(data.enrollment_ids)
        valid = set(
            (
                await db.execute(
                    select(Enrollment.id)
                    .join(Student, Student.id == Enrollment.student_id)
                    .where(
                        Enrollment.id.in_(wanted),
                        Enrollment.academic_year_id == exam.academic_year_id,
                        Student.deleted_at.is_(None),
                    )
                )
            ).scalars()
        )
        invalid = sorted(wanted - valid)
        if invalid:
            raise ValidationFailed(
                "Some students are not enrolled in the exam's academic year",
                details=[{"loc": ["body", "enrollment_ids"], "msg": f"invalid: {invalid}"}],
            )
        enrollment_ids.update(valid)
    if not enrollment_ids:
        return OnlineExamAssignResult(added=0, already_assigned=0)
    stmt = (
        pg_insert(OnlineExamStudent)
        .values([{"exam_id": exam.id, "enrollment_id": e} for e in sorted(enrollment_ids)])
        .on_conflict_do_nothing(index_elements=["exam_id", "enrollment_id"])
        .returning(OnlineExamStudent.id)
    )
    added = len((await db.execute(stmt)).scalars().all())
    await audit.record(
        db,
        actor,
        "assign_students",
        "online_exam",
        exam.id,
        {"class_section_ids": data.class_section_ids, "added": added},
    )
    await db.commit()
    return OnlineExamAssignResult(added=added, already_assigned=len(enrollment_ids) - added)


def student_rows_stmt(exam_id: int) -> Select[Any]:
    return (
        select(OnlineExamStudent, Enrollment, Student, ClassSection)
        .join(Enrollment, Enrollment.id == OnlineExamStudent.enrollment_id)
        .join(Student, Student.id == Enrollment.student_id)
        .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .where(OnlineExamStudent.exam_id == exam_id)
    )


STUDENT_SORT = {
    "student_name": Student.first_name,
    "admission_no": Student.admission_no,
    "roll_no": Enrollment.roll_no,
}


async def list_students(
    db: AsyncSession,
    exam_id: int,
    params: PageParams,
    class_section_id: int | None = None,
) -> Page[OnlineExamStudentRead]:
    from app.modules.online_exams import results_service

    exam = await get_exam_or_404(db, exam_id)
    stmt = student_rows_stmt(exam.id)
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            (Student.first_name.ilike(pattern, escape="\\"))
            | (Student.last_name.ilike(pattern, escape="\\"))
            | (Student.admission_no.ilike(pattern, escape="\\"))
        )
    stmt = apply_sort(
        stmt,
        params.sort,
        STUDENT_SORT,
        [ClassSection.id, Enrollment.roll_no, Student.first_name, OnlineExamStudent.id],
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    attempts = await results_service.attempts_by_student(db, [r[0].id for r in rows])
    items: list[OnlineExamStudentRead] = []
    for es, enrollment, student, cs in rows:
        mine = attempts.get(es.id, [])
        best = results_service.best_attempt(mine)
        items.append(
            OnlineExamStudentRead(
                id=es.id,
                enrollment_id=enrollment.id,
                student_id=student.id,
                student_name=student.full_name,
                admission_no=student.admission_no,
                class_section_id=cs.id,
                class_section_label=cs.label,
                roll_no=enrollment.roll_no,
                attempts_used=len(mine),
                status=results_service.student_status(mine, exam.passing_percent),
                best_score=best.score if best else None,
                best_percentage=best.percentage if best else None,
            )
        )
    return Page[OnlineExamStudentRead](items=items, total=total, page=params.page, size=params.size)


async def remove_student(
    db: AsyncSession, actor: CurrentUser, exam_id: int, exam_student_id: int
) -> None:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    _ensure_editable(exam)
    es = await db.get(OnlineExamStudent, exam_student_id)
    if es is None or es.exam_id != exam.id:
        raise NotFound("Assigned student not found")
    has_attempt = (
        await db.execute(
            select(OnlineExamAttempt.id).where(OnlineExamAttempt.exam_student_id == es.id).limit(1)
        )
    ).first()
    if has_attempt is not None:
        raise Conflict(
            "This student has attempted the exam and cannot be removed",
            code="student_has_attempts",
        )
    enrollment_id = es.enrollment_id
    await delete_or_conflict(db, es, "This student has attempts and cannot be removed")
    await audit.record(
        db, actor, "remove_student", "online_exam", exam.id, {"enrollment_id": enrollment_id}
    )
    await db.commit()
