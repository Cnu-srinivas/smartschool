"""Question bank: CRUD, image uploads and CSV import (legacy ``admin/Question.php`` with its
bugs fixed: rich text is allowlist-sanitised, every field is validated, imports report every
problem per line and import nothing when a row is invalid)."""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from typing import Any

from fastapi import UploadFile
from pydantic import ValidationError
from sqlalchemy import Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.storage import FileKind, Storage
from app.modules.files import service as file_service
from app.modules.online_exams.common import (
    QUESTION_IMAGE_CATEGORY,
    class_names,
    clean_html,
    ensure_class,
    ensure_subject,
    file_ref,
    get_question_or_404,
    image_url,
    owned_upload,
    subject_names,
)
from app.modules.online_exams.models import (
    OnlineExam,
    OnlineExamAttempt,
    OnlineExamItem,
    OnlineExamQuestion,
    OnlineExamQuestionOption,
    OnlineExamStudent,
    OnlineQuestionLevel,
    OnlineQuestionType,
)
from app.modules.online_exams.schemas import (
    OnlineExamFileRef,
    OnlineExamLookup,
    OnlineExamLookups,
    OnlineQuestionCreate,
    OnlineQuestionImportReport,
    OnlineQuestionImportRowError,
    OnlineQuestionOptionInput,
    OnlineQuestionOptionRead,
    OnlineQuestionRead,
    OnlineQuestionUpdate,
)

SORTABLE = {
    "id": OnlineExamQuestion.id,
    "created_at": OnlineExamQuestion.created_at,
    "updated_at": OnlineExamQuestion.updated_at,
    "question_type": OnlineExamQuestion.question_type,
    "level": OnlineExamQuestion.level,
}
TF_LABELS = ("True", "False")


# --- Reads --------------------------------------------------------------------------------------


async def _exam_usage(db: AsyncSession, question_ids: Sequence[int]) -> dict[int, int]:
    if not question_ids:
        return {}
    rows = await db.execute(
        select(OnlineExamItem.question_id, func.count(func.distinct(OnlineExamItem.exam_id)))
        .join(OnlineExam, OnlineExam.id == OnlineExamItem.exam_id)
        .where(OnlineExamItem.question_id.in_(question_ids), OnlineExam.deleted_at.is_(None))
        .group_by(OnlineExamItem.question_id)
    )
    return {qid: int(count) for qid, count in rows}


async def _locked(db: AsyncSession, question_ids: Sequence[int]) -> set[int]:
    """Questions used in an exam that already has attempts."""
    if not question_ids:
        return set()
    rows = await db.execute(
        select(OnlineExamItem.question_id)
        .join(OnlineExamStudent, OnlineExamStudent.exam_id == OnlineExamItem.exam_id)
        .join(OnlineExamAttempt, OnlineExamAttempt.exam_student_id == OnlineExamStudent.id)
        .where(OnlineExamItem.question_id.in_(question_ids))
        .distinct()
    )
    return set(rows.scalars())


def true_false_answer(question: OnlineExamQuestion) -> bool | None:
    if question.question_type is not OnlineQuestionType.TRUE_FALSE:
        return None
    for option in question.options:
        if option.is_correct:
            return option.text == TF_LABELS[0]
    return None


async def to_reads(
    db: AsyncSession, questions: Sequence[OnlineExamQuestion]
) -> list[OnlineQuestionRead]:
    ids = [q.id for q in questions]
    subjects = await subject_names(db, (q.subject_id for q in questions))
    classes = await class_names(db, (q.class_id for q in questions))
    usage = await _exam_usage(db, ids)
    locked = await _locked(db, ids)
    return [
        OnlineQuestionRead(
            id=q.id,
            subject_id=q.subject_id,
            subject_name=subjects.get(q.subject_id),
            class_id=q.class_id,
            class_name=classes.get(q.class_id) if q.class_id else None,
            question_type=q.question_type,
            level=q.level,
            question_html=q.question_html,
            image_file_id=q.image_file_id,
            image_url=image_url(q.image_file_id),
            explanation_html=q.explanation_html,
            word_limit=q.word_limit,
            options=[OnlineQuestionOptionRead.model_validate(o) for o in q.options],
            true_false_answer=true_false_answer(q),
            exam_count=usage.get(q.id, 0),
            is_locked=q.id in locked,
            created_at=q.created_at,
            updated_at=q.updated_at,
        )
        for q in questions
    ]


def _list_stmt(
    search: str | None,
    subject_id: int | None,
    class_id: int | None,
    question_type: OnlineQuestionType | None,
    level: OnlineQuestionLevel | None,
    exclude_exam_id: int | None,
) -> Select[Any]:
    stmt = select(OnlineExamQuestion).where(OnlineExamQuestion.deleted_at.is_(None))
    if search:
        stmt = stmt.where(OnlineExamQuestion.question_html.ilike(like_pattern(search), escape="\\"))
    if subject_id is not None:
        stmt = stmt.where(OnlineExamQuestion.subject_id == subject_id)
    if class_id is not None:
        stmt = stmt.where(OnlineExamQuestion.class_id == class_id)
    if question_type is not None:
        stmt = stmt.where(OnlineExamQuestion.question_type == question_type)
    if level is not None:
        stmt = stmt.where(OnlineExamQuestion.level == level)
    if exclude_exam_id is not None:
        used = select(OnlineExamItem.question_id).where(OnlineExamItem.exam_id == exclude_exam_id)
        stmt = stmt.where(OnlineExamQuestion.id.not_in(used))
    return stmt


async def list_questions(
    db: AsyncSession,
    params: PageParams,
    *,
    subject_id: int | None = None,
    class_id: int | None = None,
    question_type: OnlineQuestionType | None = None,
    level: OnlineQuestionLevel | None = None,
    exclude_exam_id: int | None = None,
) -> Page[OnlineQuestionRead]:
    stmt = _list_stmt(params.search, subject_id, class_id, question_type, level, exclude_exam_id)
    stmt = apply_sort(stmt, params.sort or "-created_at", SORTABLE, [OnlineExamQuestion.id.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[OnlineQuestionRead](
        items=await to_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def read_question(db: AsyncSession, question_id: int) -> OnlineQuestionRead:
    question = await get_question_or_404(db, question_id)
    return (await to_reads(db, [question]))[0]


async def lookups(db: AsyncSession) -> OnlineExamLookups:
    from app.modules.core_academics.models import SchoolClass, Subject

    subjects = await db.execute(
        select(Subject.id, Subject.name)
        .where(Subject.deleted_at.is_(None), Subject.is_active.is_(True))
        .order_by(Subject.name)
    )
    classes = await db.execute(
        select(SchoolClass.id, SchoolClass.name)
        .where(SchoolClass.deleted_at.is_(None), SchoolClass.is_active.is_(True))
        .order_by(SchoolClass.sort_order, SchoolClass.name)
    )
    return OnlineExamLookups(
        subjects=[OnlineExamLookup(id=r.id, name=r.name) for r in subjects],
        classes=[OnlineExamLookup(id=r.id, name=r.name) for r in classes],
    )


# --- Writes -------------------------------------------------------------------------------------


def _option_rows(question_id: int, data: OnlineQuestionCreate) -> list[OnlineExamQuestionOption]:
    if data.question_type is OnlineQuestionType.TRUE_FALSE:
        answer = bool(data.true_false_answer)
        return [
            OnlineExamQuestionOption(
                question_id=question_id, text=TF_LABELS[0], is_correct=answer, sort_order=0
            ),
            OnlineExamQuestionOption(
                question_id=question_id, text=TF_LABELS[1], is_correct=not answer, sort_order=1
            ),
        ]
    return [
        OnlineExamQuestionOption(
            question_id=question_id, text=o.text, is_correct=o.is_correct, sort_order=i
        )
        for i, o in enumerate(data.options)
    ]


async def _check_image(
    db: AsyncSession, actor: CurrentUser, file_id: int | None, current: int | None
) -> None:
    if file_id is None or file_id == current:
        return
    stored = await owned_upload(
        db, file_id, user_id=actor.id, category=QUESTION_IMAGE_CATEGORY, field="image_file_id"
    )
    if not stored.content_type.startswith("image/"):  # pragma: no cover - upload checks kind
        raise ValidationFailed("The question image must be an image")


async def _validated(db: AsyncSession, data: OnlineQuestionCreate) -> OnlineQuestionCreate:
    await ensure_subject(db, data.subject_id)
    await ensure_class(db, data.class_id)
    html = clean_html(data.question_html, field="question_html", required=True)
    explanation = clean_html(data.explanation_html, field="explanation_html")
    return data.model_copy(update={"question_html": html, "explanation_html": explanation})


def _snapshot(question: OnlineExamQuestion) -> dict[str, Any]:
    return {
        **audit.snapshot(
            question,
            ["subject_id", "class_id", "question_type", "level", "image_file_id", "word_limit"],
        ),
        "options": [{"text": o.text, "is_correct": o.is_correct} for o in question.options],
    }


async def create_question(
    db: AsyncSession, actor: CurrentUser, data: OnlineQuestionCreate
) -> OnlineQuestionRead:
    data = await _validated(db, data)
    await _check_image(db, actor, data.image_file_id, None)
    question = OnlineExamQuestion(
        subject_id=data.subject_id,
        class_id=data.class_id,
        question_type=data.question_type,
        level=data.level,
        question_html=data.question_html,
        image_file_id=data.image_file_id,
        explanation_html=data.explanation_html,
        word_limit=data.word_limit,
        created_by_id=actor.id,
    )
    db.add(question)
    await db.flush()
    db.add_all(_option_rows(question.id, data))
    await db.flush()
    await db.refresh(question, attribute_names=["options"])
    await audit.record(
        db, actor, "create", "online_exam_question", question.id, _snapshot(question)
    )
    await db.commit()
    return (await to_reads(db, [question]))[0]


def _current_payload(question: OnlineExamQuestion) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "subject_id": question.subject_id,
        "class_id": question.class_id,
        "question_type": question.question_type,
        "level": question.level,
        "question_html": question.question_html,
        "image_file_id": question.image_file_id,
        "explanation_html": question.explanation_html,
        "word_limit": question.word_limit,
        "options": [],
        "true_false_answer": true_false_answer(question),
    }
    if question.question_type in (
        OnlineQuestionType.SINGLE_CHOICE,
        OnlineQuestionType.MULTIPLE_CHOICE,
    ):
        payload["options"] = [
            OnlineQuestionOptionInput(text=o.text, is_correct=o.is_correct)
            for o in question.options
        ]
    return payload


async def update_question(
    db: AsyncSession, actor: CurrentUser, question_id: int, data: OnlineQuestionUpdate
) -> OnlineQuestionRead:
    question = await get_question_or_404(db, question_id)
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        return (await to_reads(db, [question]))[0]
    merged = _current_payload(question)
    if "options" in changes:
        merged["options"] = data.options or []
    for key in changes:
        if key != "options":
            merged[key] = getattr(data, key)
    type_changed = "question_type" in changes and data.question_type is not question.question_type
    if type_changed:
        # A new type starts from what the request sends, not from the old answer shape.
        if "options" not in changes:
            merged["options"] = []
        if "true_false_answer" not in changes:
            merged["true_false_answer"] = None
        if "word_limit" not in changes:
            merged["word_limit"] = None
    try:
        payload = OnlineQuestionCreate.model_validate(merged)
    except ValidationError as exc:
        raise ValidationFailed(
            "Invalid question",
            details=[
                {"loc": ["body", *map(str, e["loc"])], "msg": e["msg"], "type": e["type"]}
                for e in exc.errors(include_url=False, include_context=False)
            ],
        ) from exc
    payload = await _validated(db, payload)
    current_key = [(o.text, o.is_correct) for o in _current_payload(question)["options"]]
    new_key = [(o.text, o.is_correct) for o in payload.options]
    answer_changed = (
        type_changed
        or ("options" in changes and new_key != current_key)
        or (
            "true_false_answer" in changes
            and payload.true_false_answer != true_false_answer(question)
        )
    )
    if answer_changed and question.id in await _locked(db, [question.id]):
        raise Conflict(
            "This question is used in an exam that has attempts; its type and options can no "
            "longer change",
            code="question_locked",
        )
    await _check_image(db, actor, payload.image_file_id, question.image_file_id)
    before = _snapshot(question)
    question.subject_id = payload.subject_id
    question.class_id = payload.class_id
    question.question_type = payload.question_type
    question.level = payload.level
    question.question_html = payload.question_html
    question.image_file_id = payload.image_file_id
    question.explanation_html = payload.explanation_html
    question.word_limit = payload.word_limit
    if answer_changed:
        await db.execute(
            delete(OnlineExamQuestionOption).where(
                OnlineExamQuestionOption.question_id == question.id
            )
        )
        db.add_all(_option_rows(question.id, payload))
    await db.flush()
    await db.refresh(question, attribute_names=["options"])
    changes_log = audit.diff(before, _snapshot(question))
    if "question_html" in changes:
        changes_log["question_html"] = {"changed": True}
    await audit.record(db, actor, "update", "online_exam_question", question.id, changes_log)
    await db.commit()
    return (await to_reads(db, [question]))[0]


async def delete_question(db: AsyncSession, actor: CurrentUser, question_id: int) -> None:
    question = await get_question_or_404(db, question_id)
    usage = await _exam_usage(db, [question.id])
    if usage.get(question.id):
        raise Conflict(
            "This question is used in an online exam; remove it from the exam first",
            code="in_use",
            details={"exam_count": usage[question.id]},
        )
    question.soft_delete()
    await audit.record(db, actor, "delete", "online_exam_question", question.id)
    await db.commit()


async def upload_question_image(
    db: AsyncSession, storage: Storage, actor: CurrentUser, upload: UploadFile
) -> OnlineExamFileRef:
    stored = await file_service.save_upload(
        db, storage, actor, upload, kind=FileKind.IMAGE, category=QUESTION_IMAGE_CATEGORY
    )
    await db.commit()
    ref = file_ref(stored)
    assert ref is not None  # noqa: S101 - just stored
    return ref


# --- CSV import ---------------------------------------------------------------------------------

IMPORT_MAX_BYTES = 2 * 1024 * 1024
IMPORT_MAX_ROWS = 1000
OPTION_COLUMNS = ("option_a", "option_b", "option_c", "option_d", "option_e", "option_f")
IMPORT_COLUMNS = (
    "question_type",
    "level",
    "question",
    *OPTION_COLUMNS,
    "correct",
    "word_limit",
    "explanation",
)
REQUIRED_IMPORT_COLUMNS = ("question_type", "question")
# Legacy spellings are accepted too (docs/22 §11.3: singlechoice, multichoice, opt_a ...).
TYPE_ALIASES = {
    "single_choice": OnlineQuestionType.SINGLE_CHOICE,
    "singlechoice": OnlineQuestionType.SINGLE_CHOICE,
    "single": OnlineQuestionType.SINGLE_CHOICE,
    "multiple_choice": OnlineQuestionType.MULTIPLE_CHOICE,
    "multichoice": OnlineQuestionType.MULTIPLE_CHOICE,
    "multiple": OnlineQuestionType.MULTIPLE_CHOICE,
    "true_false": OnlineQuestionType.TRUE_FALSE,
    "truefalse": OnlineQuestionType.TRUE_FALSE,
    "descriptive": OnlineQuestionType.DESCRIPTIVE,
}
COLUMN_ALIASES = {"opt_a": "option_a", "opt_b": "option_b", "opt_c": "option_c",
                  "opt_d": "option_d", "opt_e": "option_e", "opt_f": "option_f",
                  "difficulty": "level", "answer": "correct"}  # fmt: skip
TRUE_VALUES = {"true", "t", "yes", "1"}
FALSE_VALUES = {"false", "f", "no", "0"}
EXAMPLE_ROWS = (
    {"question_type": "single_choice", "level": "low", "question": "2 + 2 = ?",
     "option_a": "3", "option_b": "4", "option_c": "5", "correct": "B"},
    {"question_type": "multiple_choice", "level": "medium", "question": "Prime numbers?",
     "option_a": "2", "option_b": "4", "option_c": "5", "correct": "A,C"},
    {"question_type": "true_false", "level": "low", "question": "The sun is a star.",
     "correct": "true"},
    {"question_type": "descriptive", "level": "high", "question": "Explain photosynthesis.",
     "word_limit": "200"},
)  # fmt: skip


def import_template_csv() -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=IMPORT_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in EXAMPLE_ROWS:
        writer.writerow({c: row.get(c, "") for c in IMPORT_COLUMNS})
    return buffer.getvalue()


def _letter_index(token: str) -> int | None:
    token = token.strip().lower().removeprefix("opt_").removeprefix("option_")
    if len(token) == 1 and "a" <= token <= "f":
        return ord(token) - ord("a")
    return None


def _parse_row(
    line: int,
    raw: dict[str, str],
    subject_id: int,
    class_id: int | None,
    errors: list[OnlineQuestionImportRowError],
) -> OnlineQuestionCreate | None:
    def fail(column: str | None, message: str) -> None:
        errors.append(OnlineQuestionImportRowError(row=line, column=column, message=message))

    count_before = len(errors)
    type_raw = raw.get("question_type", "").strip().lower().replace("-", "_").replace(" ", "_")
    kind = TYPE_ALIASES.get(type_raw)
    if kind is None:
        fail("question_type", f"Unknown question type '{raw.get('question_type', '')}'")
    level_raw = raw.get("level", "").strip().lower() or OnlineQuestionLevel.MEDIUM.value
    try:
        level = OnlineQuestionLevel(level_raw)
    except ValueError:
        fail("level", f"Unknown level '{level_raw}' (use low, medium or high)")
        level = OnlineQuestionLevel.MEDIUM
    text_value = raw.get("question", "").strip()
    if not text_value:
        fail("question", "The question text is required")
    options = [(c, raw.get(c, "").strip()) for c in OPTION_COLUMNS]
    filled = [(i, value) for i, (_c, value) in enumerate(options) if value]
    correct_raw = raw.get("correct", "").strip()
    word_limit: int | None = None
    if raw.get("word_limit", "").strip():
        try:
            word_limit = int(raw["word_limit"].strip())
            if word_limit < 1:
                raise ValueError
        except ValueError:
            fail("word_limit", "The word limit must be a positive whole number")
    option_inputs: list[OnlineQuestionOptionInput] = []
    tf_answer: bool | None = None
    if kind in (OnlineQuestionType.SINGLE_CHOICE, OnlineQuestionType.MULTIPLE_CHOICE):
        if any(i != pos for pos, (i, _v) in enumerate(filled)):
            fail("option_a", "Options must be filled in order (A, B, C ...) without gaps")
        tokens = [
            t for t in correct_raw.replace("|", ",").replace(";", ",").split(",") if t.strip()
        ]
        indexes = [_letter_index(t) for t in tokens]
        if not tokens:
            fail("correct", "The correct option(s) are required, e.g. B or A,C")
        elif any(i is None or i >= len(filled) for i in indexes):
            fail("correct", f"'{correct_raw}' does not name a filled option")
        correct_set = {i for i in indexes if i is not None}
        option_inputs = [
            OnlineQuestionOptionInput(text=value[:1000], is_correct=i in correct_set)
            for i, value in filled
        ]
    elif kind is OnlineQuestionType.TRUE_FALSE:
        if correct_raw.lower() in TRUE_VALUES:
            tf_answer = True
        elif correct_raw.lower() in FALSE_VALUES:
            tf_answer = False
        else:
            fail("correct", "The answer of a true/false question must be true or false")
        if filled:
            fail("option_a", "True/false questions take no options")
    elif kind is OnlineQuestionType.DESCRIPTIVE and (filled or correct_raw):
        fail("correct", "Descriptive questions take no options or correct answer")
    if kind is not OnlineQuestionType.DESCRIPTIVE and word_limit is not None:
        fail("word_limit", "A word limit is only allowed for descriptive questions")
    if len(errors) > count_before or kind is None:
        return None
    try:
        return OnlineQuestionCreate(
            subject_id=subject_id,
            class_id=class_id,
            question_type=kind,
            level=level,
            question_html=text_value,
            explanation_html=raw.get("explanation", "").strip() or None,
            word_limit=word_limit,
            options=option_inputs,
            true_false_answer=tf_answer,
        )
    except ValidationError as exc:
        for err in exc.errors(include_url=False):
            message = str(err["msg"]).removeprefix("Value error, ")
            fail(str(err["loc"][0]) if err["loc"] else None, message)
        return None


def _read_csv(content: bytes) -> tuple[list[str], list[list[str]]]:
    if len(content) > IMPORT_MAX_BYTES:
        raise ValidationFailed("The file exceeds the 2 MB limit", code="file_rejected")
    try:
        text_value = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationFailed(
            "The file must be a UTF-8 encoded CSV", code="file_rejected"
        ) from exc
    try:
        rows = list(csv.reader(io.StringIO(text_value)))
    except csv.Error as exc:
        raise ValidationFailed(f"Malformed CSV: {exc}", code="file_rejected") from exc
    if not rows or not any(cell.strip() for cell in rows[0]):
        raise ValidationFailed("The file is empty (a header row is required)", code="file_rejected")
    header = [COLUMN_ALIASES.get(h.strip().lower(), h.strip().lower()) for h in rows[0]]
    unknown = [h for h in header if h and h not in IMPORT_COLUMNS]
    missing = [c for c in REQUIRED_IMPORT_COLUMNS if c not in header]
    if unknown or missing:
        raise ValidationFailed(
            "The header row does not match the template",
            code="invalid_columns",
            details={"unknown": unknown, "missing": missing, "expected": list(IMPORT_COLUMNS)},
        )
    body = [r for r in rows[1:] if any(cell.strip() for cell in r)]
    if len(body) > IMPORT_MAX_ROWS:
        raise ValidationFailed(
            f"At most {IMPORT_MAX_ROWS} questions per file", code="too_many_rows"
        )
    return header, rows[1:]


async def import_questions(
    db: AsyncSession,
    actor: CurrentUser,
    content: bytes,
    *,
    subject_id: int,
    class_id: int | None,
    dry_run: bool,
) -> OnlineQuestionImportReport:
    await ensure_subject(db, subject_id)
    await ensure_class(db, class_id)
    header, rows = _read_csv(content)
    errors: list[OnlineQuestionImportRowError] = []
    parsed: list[OnlineQuestionCreate] = []
    total = 0
    for offset, cells in enumerate(rows, start=2):
        if not any(cell.strip() for cell in cells):
            continue
        total += 1
        raw = {
            header[i]: cells[i] if i < len(cells) else "" for i in range(len(header)) if header[i]
        }
        item = _parse_row(offset, raw, subject_id, class_id, errors)
        if item is not None:
            parsed.append(item)
    report = OnlineQuestionImportReport(
        total_rows=total, valid_rows=len(parsed), errors=errors, dry_run=dry_run
    )
    if total == 0:
        raise ValidationFailed("The file has no question rows", code="file_rejected")
    if errors or dry_run:
        return report
    for item in parsed:
        clean = await _validated(db, item)
        question = OnlineExamQuestion(
            subject_id=clean.subject_id,
            class_id=clean.class_id,
            question_type=clean.question_type,
            level=clean.level,
            question_html=clean.question_html,
            explanation_html=clean.explanation_html,
            word_limit=clean.word_limit,
            created_by_id=actor.id,
        )
        db.add(question)
        await db.flush()
        db.add_all(_option_rows(question.id, clean))
    await db.flush()
    await audit.record(
        db,
        actor,
        "import",
        "online_exam_question",
        None,
        {"created": len(parsed), "subject_id": subject_id, "class_id": class_id},
    )
    await db.commit()
    return report.model_copy(update={"created": len(parsed), "committed": True})
