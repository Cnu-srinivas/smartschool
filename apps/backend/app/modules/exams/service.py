"""Exam setup: grading scales, divisions, groups, exams, links, schedule, students, templates.

Marks entry lives in ``marks_service``; results, ranks, publishing and PDFs in
``results_service``. Everything that changes an exam's inputs is refused while the exam is
published ("lock after publish").
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import delete_or_conflict
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection, SchoolClass, Section, Subject
from app.modules.core_students.models import Enrollment, Student
from app.modules.exams import computation as calc
from app.modules.exams.models import (
    Exam,
    ExamGroup,
    ExamGroupLink,
    ExamMark,
    ExamPrintTemplate,
    ExamStudent,
    ExamSubject,
    ExamType,
    GradingBand,
    GradingScale,
    MarkDivision,
    TemplateKind,
)
from app.modules.exams.schemas import (
    AssignResult,
    BandIn,
    DivisionCreate,
    DivisionRead,
    DivisionUpdate,
    ExamCreate,
    ExamGroupCreate,
    ExamGroupRead,
    ExamGroupUpdate,
    ExamRead,
    ExamStudentRead,
    ExamStudentsAssign,
    ExamStudentUpdate,
    ExamSubjectCreate,
    ExamSubjectRead,
    ExamSubjectUpdate,
    ExamUpdate,
    GradingScaleCreate,
    GradingScaleRead,
    GradingScaleUpdate,
    LinkRead,
    LinksUpdate,
    Option,
    ScheduleRow,
    TemplateCreate,
    TemplateRead,
    TemplateUpdate,
)
from app.modules.students import service as students_service

logger = structlog.get_logger(__name__)


def emit(event: str, **payload: Any) -> None:
    """In-module domain event (see docs: communications may subscribe to these log events)."""
    logger.info("domain_event", event_name=event, **payload)


# --- Lookups -------------------------------------------------------------------------------


async def class_section_options(db: AsyncSession) -> list[Option]:
    stmt = (
        select(ClassSection)
        .join(SchoolClass, SchoolClass.id == ClassSection.class_id)
        .join(Section, Section.id == ClassSection.section_id)
        .where(
            ClassSection.is_active.is_(True),
            SchoolClass.deleted_at.is_(None),
            Section.deleted_at.is_(None),
        )
        .order_by(SchoolClass.sort_order, SchoolClass.name, Section.name)
    )
    return [Option(id=cs.id, label=cs.label) for cs in (await db.execute(stmt)).scalars()]


async def subject_options(db: AsyncSession) -> list[Option]:
    stmt = (
        select(Subject)
        .where(Subject.deleted_at.is_(None), Subject.is_active.is_(True))
        .order_by(Subject.name)
    )
    return [
        Option(id=s.id, label=f"{s.name} ({s.code})" if s.code else s.name)
        for s in (await db.execute(stmt)).scalars()
    ]


async def class_section_or_404(db: AsyncSession, class_section_id: int) -> ClassSection:
    cs = await db.get(ClassSection, class_section_id)
    if cs is None:
        raise NotFound("Class section not found")
    return cs


# --- Grading scales ------------------------------------------------------------------------

SCALE_SORT = {"name": GradingScale.name}


def bands_of(scale: GradingScale | None) -> tuple[calc.Band, ...]:
    if scale is None:
        return ()
    return tuple(
        calc.Band(b.min_percent, b.max_percent, b.grade, b.grade_point, b.remark)
        for b in sorted(scale.bands, key=lambda b: b.min_percent)
    )


def _check_bands(bands: Sequence[BandIn], *, require_points: bool = False) -> None:
    problems = calc.validate_bands(
        [calc.Band(b.min_percent, b.max_percent, b.grade, b.grade_point) for b in bands],
        require_points=require_points,
    )
    if problems:
        raise ValidationFailed(
            "Invalid grade bands", code="invalid_bands", details={"bands": problems}
        )


async def _scale_or_404(db: AsyncSession, scale_id: int) -> GradingScale:
    scale = await db.get(GradingScale, scale_id)
    if scale is None or scale.deleted_at is not None:
        raise NotFound("Grading scale not found")
    return scale


async def _scale_groups(db: AsyncSession, scale_id: int) -> list[ExamGroup]:
    stmt = select(ExamGroup).where(
        ExamGroup.grading_scale_id == scale_id, ExamGroup.deleted_at.is_(None)
    )
    return list((await db.execute(stmt)).scalars().all())


async def _scale_read(db: AsyncSession, scale: GradingScale) -> GradingScaleRead:
    read = GradingScaleRead.model_validate(scale)
    read.bands.sort(key=lambda b: b.min_percent)
    read.in_use = bool(await _scale_groups(db, scale.id))
    return read


async def list_scales(db: AsyncSession, params: PageParams) -> Page[GradingScaleRead]:
    stmt: Select[Any] = select(GradingScale).where(GradingScale.deleted_at.is_(None))
    if params.search:
        stmt = stmt.where(GradingScale.name.ilike(like_pattern(params.search), escape="\\"))
    stmt = apply_sort(stmt, params.sort, SCALE_SORT, [GradingScale.name])
    rows, total = await paginate(db, stmt, params)
    return Page[GradingScaleRead](
        items=[await _scale_read(db, r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def read_scale(db: AsyncSession, scale_id: int) -> GradingScaleRead:
    return await _scale_read(db, await _scale_or_404(db, scale_id))


async def _scale_name_taken(db: AsyncSession, name: str, exclude: int | None = None) -> bool:
    stmt = select(GradingScale.id).where(
        func.lower(GradingScale.name) == name.lower(), GradingScale.deleted_at.is_(None)
    )
    if exclude:
        stmt = stmt.where(GradingScale.id != exclude)
    return (await db.execute(stmt.limit(1))).first() is not None


def _band_rows(bands: Sequence[BandIn]) -> list[GradingBand]:
    return [GradingBand(**b.model_dump()) for b in sorted(bands, key=lambda b: b.min_percent)]


def _bands_audit(bands: Sequence[Any]) -> list[dict[str, Any]]:
    return [
        {
            "grade": b.grade,
            "min": str(b.min_percent),
            "max": str(b.max_percent),
            "point": None if b.grade_point is None else str(b.grade_point),
        }
        for b in bands
    ]


async def create_scale(
    db: AsyncSession, actor: CurrentUser, data: GradingScaleCreate
) -> GradingScaleRead:
    _check_bands(data.bands)
    if await _scale_name_taken(db, data.name):
        raise Conflict("A grading scale with this name exists", code="duplicate_name")
    scale = GradingScale(
        name=data.name,
        description=data.description,
        is_active=data.is_active,
        bands=_band_rows(data.bands),
    )
    db.add(scale)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "grading_scale",
        scale.id,
        {"name": scale.name, "bands": _bands_audit(data.bands)},
    )
    await db.commit()
    return await read_scale(db, scale.id)


async def update_scale(
    db: AsyncSession, actor: CurrentUser, scale_id: int, data: GradingScaleUpdate
) -> GradingScaleRead:
    scale = await _scale_or_404(db, scale_id)
    changes = data.model_dump(exclude_unset=True)
    groups = await _scale_groups(db, scale.id)
    if data.bands is not None:
        needs_points = any(g.exam_type is ExamType.GPA for g in groups)
        _check_bands(data.bands, require_points=needs_points)
        if groups and await _any_published(db, [g.id for g in groups]):
            raise Conflict(
                "The scale is used by published exams; unpublish them first",
                code="scale_in_use_published",
            )
    if data.name and await _scale_name_taken(db, data.name, exclude=scale.id):
        raise Conflict("A grading scale with this name exists", code="duplicate_name")
    before = {"name": scale.name, "is_active": scale.is_active, "bands": _bands_audit(scale.bands)}
    for field in ("name", "description", "is_active"):
        if field in changes and (changes[field] is not None or field == "description"):
            setattr(scale, field, changes[field])
    if data.bands is not None:
        scale.bands.clear()
        await db.flush()
        scale.bands.extend(_band_rows(data.bands))
    await db.flush()
    after = {"name": scale.name, "is_active": scale.is_active, "bands": _bands_audit(scale.bands)}
    await audit.record(db, actor, "update", "grading_scale", scale.id, audit.diff(before, after))
    await db.commit()
    await db.refresh(scale, attribute_names=["bands"])
    return await _scale_read(db, scale)


async def delete_scale(db: AsyncSession, actor: CurrentUser, scale_id: int) -> None:
    scale = await _scale_or_404(db, scale_id)
    if await _scale_groups(db, scale.id):
        raise Conflict("The grading scale is used by exam groups", code="in_use")
    scale.soft_delete()
    await audit.record(db, actor, "delete", "grading_scale", scale.id, {"name": scale.name})
    await db.commit()


# --- Divisions -----------------------------------------------------------------------------


async def list_divisions(db: AsyncSession) -> list[DivisionRead]:
    stmt = select(MarkDivision).order_by(MarkDivision.min_percent.desc())
    return [DivisionRead.model_validate(d) for d in (await db.execute(stmt)).scalars()]


async def division_ranges(db: AsyncSession) -> list[tuple[str, Decimal, Decimal]]:
    return [(d.name, d.min_percent, d.max_percent) for d in await list_divisions(db)]


async def _check_division(
    db: AsyncSession, name: str, low: Decimal, high: Decimal, exclude: int | None = None
) -> None:
    if low > high:
        raise ValidationFailed("min_percent must not exceed max_percent")
    for d in (await db.execute(select(MarkDivision))).scalars():
        if d.id == exclude:
            continue
        if d.name.lower() == name.lower():
            raise Conflict("A division with this name exists", code="duplicate_name")
        if low <= d.max_percent and high >= d.min_percent:
            raise Conflict(
                f"The range overlaps division {d.name}",
                code="overlapping_division",
                details={"division_id": d.id},
            )


async def create_division(
    db: AsyncSession, actor: CurrentUser, data: DivisionCreate
) -> DivisionRead:
    await _check_division(db, data.name, data.min_percent, data.max_percent)
    row = MarkDivision(**data.model_dump())
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", "mark_division", row.id, data.model_dump())
    await db.commit()
    return DivisionRead.model_validate(row)


async def update_division(
    db: AsyncSession, actor: CurrentUser, division_id: int, data: DivisionUpdate
) -> DivisionRead:
    row = await db.get(MarkDivision, division_id)
    if row is None:
        raise NotFound("Division not found")
    name = data.name or row.name
    low = data.min_percent if data.min_percent is not None else row.min_percent
    high = data.max_percent if data.max_percent is not None else row.max_percent
    await _check_division(db, name, low, high, exclude=row.id)
    before = audit.snapshot(row, ["name", "min_percent", "max_percent"])
    row.name, row.min_percent, row.max_percent = name, low, high
    await audit.record(
        db,
        actor,
        "update",
        "mark_division",
        row.id,
        audit.diff(before, audit.snapshot(row, ["name", "min_percent", "max_percent"])),
    )
    await db.commit()
    return DivisionRead.model_validate(row)


async def delete_division(db: AsyncSession, actor: CurrentUser, division_id: int) -> None:
    row = await db.get(MarkDivision, division_id)
    if row is None:
        raise NotFound("Division not found")
    name = row.name
    await db.delete(row)
    await audit.record(db, actor, "delete", "mark_division", division_id, {"name": name})
    await db.commit()


# --- Exam groups ---------------------------------------------------------------------------

GROUP_SORT = {"name": ExamGroup.name, "created_at": ExamGroup.created_at}
GROUP_FIELDS = (
    "name",
    "exam_type",
    "grading_scale_id",
    "rank_method",
    "absent_policy",
    "consolidated_pass_percent",
    "description",
    "is_active",
)


async def group_or_404(db: AsyncSession, group_id: int) -> ExamGroup:
    group = await db.get(ExamGroup, group_id)
    if group is None or group.deleted_at is not None:
        raise NotFound("Exam group not found")
    return group


async def _group_read(db: AsyncSession, group: ExamGroup) -> ExamGroupRead:
    read = ExamGroupRead.model_validate(group)
    if group.grading_scale_id:
        scale = await db.get(GradingScale, group.grading_scale_id)
        read.grading_scale_name = scale.name if scale else None
    read.exam_count = int(
        (
            await db.execute(
                select(func.count()).where(
                    Exam.exam_group_id == group.id, Exam.deleted_at.is_(None)
                )
            )
        ).scalar_one()
    )
    return read


async def _validate_group(
    db: AsyncSession, exam_type: ExamType, scale_id: int | None
) -> GradingScale | None:
    scale = await _scale_or_404(db, scale_id) if scale_id else None
    if exam_type in (ExamType.GRADE_ONLY, ExamType.GPA) and scale is None:
        raise ValidationFailed(
            "Grade-only and GPA exam groups need a grading scale",
            code="scale_required",
            details={"field": "grading_scale_id"},
        )
    if (
        exam_type is ExamType.GPA
        and scale is not None
        and any(b.grade_point is None for b in scale.bands)
    ):
        raise ValidationFailed(
            "GPA exam groups need a scale with a grade point on every band",
            code="scale_needs_points",
            details={"field": "grading_scale_id"},
        )
    return scale


async def _group_name_taken(db: AsyncSession, name: str, exclude: int | None = None) -> bool:
    stmt = select(ExamGroup.id).where(
        func.lower(ExamGroup.name) == name.lower(), ExamGroup.deleted_at.is_(None)
    )
    if exclude:
        stmt = stmt.where(ExamGroup.id != exclude)
    return (await db.execute(stmt.limit(1))).first() is not None


async def list_groups(
    db: AsyncSession, params: PageParams, exam_type: ExamType | None, is_active: bool | None
) -> Page[ExamGroupRead]:
    stmt: Select[Any] = select(ExamGroup).where(ExamGroup.deleted_at.is_(None))
    if exam_type:
        stmt = stmt.where(ExamGroup.exam_type == exam_type)
    if is_active is not None:
        stmt = stmt.where(ExamGroup.is_active.is_(is_active))
    if params.search:
        stmt = stmt.where(ExamGroup.name.ilike(like_pattern(params.search), escape="\\"))
    stmt = apply_sort(stmt, params.sort, GROUP_SORT, [ExamGroup.name])
    rows, total = await paginate(db, stmt, params)
    return Page[ExamGroupRead](
        items=[await _group_read(db, r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def read_group(db: AsyncSession, group_id: int) -> ExamGroupRead:
    return await _group_read(db, await group_or_404(db, group_id))


async def create_group(
    db: AsyncSession, actor: CurrentUser, data: ExamGroupCreate
) -> ExamGroupRead:
    await _validate_group(db, data.exam_type, data.grading_scale_id)
    if await _group_name_taken(db, data.name):
        raise Conflict("An exam group with this name exists", code="duplicate_name")
    group = ExamGroup(**data.model_dump())
    db.add(group)
    await db.flush()
    await audit.record(
        db, actor, "create", "exam_group", group.id, audit.snapshot(group, GROUP_FIELDS)
    )
    await db.commit()
    return await _group_read(db, group)


async def _any_published(db: AsyncSession, group_ids: Sequence[int]) -> bool:
    stmt = select(Exam.id).where(
        Exam.exam_group_id.in_(list(group_ids)),
        Exam.is_published.is_(True),
        Exam.deleted_at.is_(None),
    )
    return (await db.execute(stmt.limit(1))).first() is not None


async def update_group(
    db: AsyncSession, actor: CurrentUser, group_id: int, data: ExamGroupUpdate
) -> ExamGroupRead:
    group = await group_or_404(db, group_id)
    changes = data.model_dump(exclude_unset=True)
    for required in ("name", "exam_type", "rank_method", "absent_policy", "is_active"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    rule_fields = {"exam_type", "grading_scale_id", "absent_policy"}
    if any(
        k in changes and changes[k] != getattr(group, k) for k in rule_fields
    ) and await _any_published(db, [group.id]):
        raise Conflict(
            "The group has published exams; unpublish them before changing the rules",
            code="exam_published",
        )
    await _validate_group(
        db,
        changes.get("exam_type", group.exam_type),
        changes.get("grading_scale_id", group.grading_scale_id),
    )
    if "name" in changes and await _group_name_taken(db, changes["name"], exclude=group.id):
        raise Conflict("An exam group with this name exists", code="duplicate_name")
    before = audit.snapshot(group, GROUP_FIELDS)
    for field, value in changes.items():
        setattr(group, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "exam_group",
        group.id,
        audit.diff(before, audit.snapshot(group, GROUP_FIELDS)),
    )
    await db.commit()
    return await _group_read(db, group)


async def delete_group(db: AsyncSession, actor: CurrentUser, group_id: int) -> None:
    group = await group_or_404(db, group_id)
    if (await _group_read(db, group)).exam_count:
        raise Conflict("Delete the group's exams first", code="in_use")
    group.soft_delete()
    await audit.record(db, actor, "delete", "exam_group", group.id, {"name": group.name})
    await db.commit()


# --- Exams ---------------------------------------------------------------------------------

EXAM_SORT = {"name": Exam.name, "created_at": Exam.created_at}
EXAM_FIELDS = ("name", "description", "overall_pass_percent", "use_exam_roll_no", "is_active")


async def exam_or_404(db: AsyncSession, exam_id: int) -> Exam:
    exam = await db.get(Exam, exam_id)
    if exam is None or exam.deleted_at is not None:
        raise NotFound("Exam not found")
    return exam


def ensure_unlocked(exam: Exam) -> None:
    if exam.is_published:
        raise Conflict("The exam is published; unpublish it to make changes", code="exam_published")


async def exam_read(db: AsyncSession, exam: Exam) -> ExamRead:
    read = ExamRead.model_validate(exam)
    group = await db.get(ExamGroup, exam.exam_group_id)
    if group:
        read.exam_group_name = group.name
        read.exam_type = group.exam_type
    read.subject_count = int(
        (await db.execute(select(func.count()).where(ExamSubject.exam_id == exam.id))).scalar_one()
    )
    read.student_count = int(
        (await db.execute(select(func.count()).where(ExamStudent.exam_id == exam.id))).scalar_one()
    )
    return read


async def list_exams(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    exam_group_id: int | None,
    is_published: bool | None,
) -> Page[ExamRead]:
    stmt: Select[Any] = select(Exam).where(
        Exam.deleted_at.is_(None), Exam.academic_year_id == year.id
    )
    if exam_group_id:
        stmt = stmt.where(Exam.exam_group_id == exam_group_id)
    if is_published is not None:
        stmt = stmt.where(Exam.is_published.is_(is_published))
    if params.search:
        stmt = stmt.where(Exam.name.ilike(like_pattern(params.search), escape="\\"))
    stmt = apply_sort(stmt, params.sort, EXAM_SORT, [Exam.created_at.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[ExamRead](
        items=[await exam_read(db, r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def read_exam(db: AsyncSession, exam_id: int) -> ExamRead:
    return await exam_read(db, await exam_or_404(db, exam_id))


async def _exam_name_taken(
    db: AsyncSession, group_id: int, year_id: int, name: str, exclude: int | None = None
) -> bool:
    stmt = select(Exam.id).where(
        Exam.exam_group_id == group_id,
        Exam.academic_year_id == year_id,
        func.lower(Exam.name) == name.lower(),
        Exam.deleted_at.is_(None),
    )
    if exclude:
        stmt = stmt.where(Exam.id != exclude)
    return (await db.execute(stmt.limit(1))).first() is not None


def _check_pass_percent(group: ExamGroup, value: Decimal | None) -> None:
    if group.exam_type is ExamType.AVERAGE and value is None:
        raise ValidationFailed(
            "Average-type exams need an overall pass percentage",
            code="pass_percent_required",
            details={"field": "overall_pass_percent"},
        )


async def create_exam(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, data: ExamCreate
) -> ExamRead:
    group = await group_or_404(db, data.exam_group_id)
    _check_pass_percent(group, data.overall_pass_percent)
    if await _exam_name_taken(db, group.id, year.id, data.name):
        raise Conflict("An exam with this name exists in the group", code="duplicate_name")
    exam = Exam(**data.model_dump(), academic_year_id=year.id)
    db.add(exam)
    await db.flush()
    await audit.record(db, actor, "create", "exam", exam.id, audit.snapshot(exam, EXAM_FIELDS))
    await db.commit()
    return await exam_read(db, exam)


async def update_exam(
    db: AsyncSession, actor: CurrentUser, exam_id: int, data: ExamUpdate
) -> ExamRead:
    exam = await exam_or_404(db, exam_id)
    group = await group_or_404(db, exam.exam_group_id)
    changes = data.model_dump(exclude_unset=True)
    for required in ("name", "use_exam_roll_no", "is_active"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    if "overall_pass_percent" in changes:
        ensure_unlocked(exam)
        _check_pass_percent(group, changes["overall_pass_percent"])
    if "name" in changes and await _exam_name_taken(
        db, group.id, exam.academic_year_id, changes["name"], exclude=exam.id
    ):
        raise Conflict("An exam with this name exists in the group", code="duplicate_name")
    before = audit.snapshot(exam, EXAM_FIELDS)
    for field, value in changes.items():
        setattr(exam, field, value)
    await audit.record(
        db, actor, "update", "exam", exam.id, audit.diff(before, audit.snapshot(exam, EXAM_FIELDS))
    )
    await db.commit()
    return await exam_read(db, exam)


async def delete_exam(db: AsyncSession, actor: CurrentUser, exam_id: int) -> None:
    exam = await exam_or_404(db, exam_id)
    ensure_unlocked(exam)
    has_marks = (
        await db.execute(
            select(ExamMark.id)
            .join(ExamSubject, ExamSubject.id == ExamMark.exam_subject_id)
            .where(ExamSubject.exam_id == exam.id)
            .limit(1)
        )
    ).first()
    if has_marks:
        raise Conflict("The exam has marks and cannot be deleted", code="in_use")
    linked = (
        await db.execute(select(ExamGroupLink.id).where(ExamGroupLink.exam_id == exam.id).limit(1))
    ).first()
    if linked:
        raise Conflict("The exam is linked in a consolidated result", code="in_use")
    await db.execute(delete(ExamStudent).where(ExamStudent.exam_id == exam.id))
    await db.execute(delete(ExamSubject).where(ExamSubject.exam_id == exam.id))
    exam.soft_delete()
    await audit.record(db, actor, "delete", "exam", exam.id, {"name": exam.name})
    await db.commit()


# --- Links ---------------------------------------------------------------------------------


async def read_links(db: AsyncSession, group_id: int, year: AcademicYear) -> list[LinkRead]:
    await group_or_404(db, group_id)
    stmt = (
        select(ExamGroupLink, Exam)
        .join(Exam, Exam.id == ExamGroupLink.exam_id)
        .where(ExamGroupLink.exam_group_id == group_id, Exam.academic_year_id == year.id)
        .order_by(Exam.created_at, Exam.id)
    )
    return [
        LinkRead(exam_id=exam.id, exam_name=exam.name, weightage=link.weightage)
        for link, exam in (await db.execute(stmt)).all()
    ]


async def update_links(
    db: AsyncSession, actor: CurrentUser, group_id: int, year: AcademicYear, data: LinksUpdate
) -> list[LinkRead]:
    group = await group_or_404(db, group_id)
    ids = [link.exam_id for link in data.links]
    if len(ids) != len(set(ids)):
        raise ValidationFailed("Each exam may be linked once", details={"field": "links"})
    if data.links:
        problems = calc.validate_weights([link.weightage for link in data.links])
        if problems:
            raise ValidationFailed(
                "Invalid exam links", code="invalid_links", details={"links": problems}
            )
        exams = (
            await db.execute(select(Exam).where(Exam.id.in_(ids), Exam.deleted_at.is_(None)))
        ).scalars()
        valid = {
            e.id for e in exams if e.exam_group_id == group.id and e.academic_year_id == year.id
        }
        if valid != set(ids):
            raise ValidationFailed(
                "Linked exams must belong to this group and academic year",
                details={"invalid_exam_ids": sorted(set(ids) - valid)},
            )
    year_exam_ids = select(Exam.id).where(Exam.academic_year_id == year.id)
    await db.execute(
        delete(ExamGroupLink).where(
            ExamGroupLink.exam_group_id == group.id, ExamGroupLink.exam_id.in_(year_exam_ids)
        )
    )
    for link in data.links:
        db.add(
            ExamGroupLink(exam_group_id=group.id, exam_id=link.exam_id, weightage=link.weightage)
        )
    await db.flush()
    await audit.record(
        db,
        actor,
        "update_links",
        "exam_group",
        group.id,
        {
            "academic_year_id": year.id,
            "links": [{"exam_id": x.exam_id, "weightage": str(x.weightage)} for x in data.links],
        },
    )
    await db.commit()
    return await read_links(db, group.id, year)


# --- Exam subjects (schedule) --------------------------------------------------------------

SUBJECT_FIELDS = (
    "exam_date",
    "start_time",
    "duration_minutes",
    "room",
    "max_marks",
    "pass_marks",
    "credit_hours",
    "sort_order",
)


async def exam_subject_or_404(db: AsyncSession, exam: Exam, exam_subject_id: int) -> ExamSubject:
    row = await db.get(ExamSubject, exam_subject_id)
    if row is None or row.exam_id != exam.id:
        raise NotFound("Exam subject not found")
    return row


async def subject_read(db: AsyncSession, row: ExamSubject) -> ExamSubjectRead:
    read = ExamSubjectRead.model_validate(row)
    cs = await db.get(ClassSection, row.class_section_id)
    subject = await db.get(Subject, row.subject_id)
    read.class_section_label = cs.label if cs else None
    read.subject_name = subject.name if subject else None
    read.subject_code = subject.code if subject else None
    read.marks_entered = int(
        (
            await db.execute(select(func.count()).where(ExamMark.exam_subject_id == row.id))
        ).scalar_one()
    )
    return read


def _subjects_stmt(exam_id: int, class_section_id: int | None) -> Select[Any]:
    stmt = select(ExamSubject).where(ExamSubject.exam_id == exam_id)
    if class_section_id:
        stmt = stmt.where(ExamSubject.class_section_id == class_section_id)
    return stmt.order_by(
        ExamSubject.sort_order,
        ExamSubject.exam_date.nulls_last(),
        ExamSubject.start_time,
        ExamSubject.id,
    )


async def exam_subjects(
    db: AsyncSession, exam_id: int, class_section_id: int | None
) -> list[ExamSubject]:
    return list((await db.execute(_subjects_stmt(exam_id, class_section_id))).scalars().all())


async def list_subjects(
    db: AsyncSession, exam_id: int, class_section_id: int | None
) -> list[ExamSubjectRead]:
    exam = await exam_or_404(db, exam_id)
    return [await subject_read(db, r) for r in await exam_subjects(db, exam.id, class_section_id)]


async def create_subject(
    db: AsyncSession, actor: CurrentUser, exam_id: int, data: ExamSubjectCreate
) -> ExamSubjectRead:
    exam = await exam_or_404(db, exam_id)
    ensure_unlocked(exam)
    await class_section_or_404(db, data.class_section_id)
    subject = await db.get(Subject, data.subject_id)
    if subject is None or subject.deleted_at is not None:
        raise ValidationFailed("Subject not found", details={"field": "subject_id"})
    duplicate = (
        await db.execute(
            select(ExamSubject.id).where(
                ExamSubject.exam_id == exam.id,
                ExamSubject.class_section_id == data.class_section_id,
                ExamSubject.subject_id == data.subject_id,
            )
        )
    ).first()
    if duplicate:
        raise Conflict(
            "This subject is already scheduled for the class section", code="duplicate_subject"
        )
    row = ExamSubject(exam_id=exam.id, **data.model_dump())
    db.add(row)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "exam_subject",
        row.id,
        {
            "exam_id": exam.id,
            "class_section_id": row.class_section_id,
            "subject_id": row.subject_id,
            **audit.snapshot(row, ["max_marks", "pass_marks", "credit_hours", "exam_date"]),
        },
    )
    await db.commit()
    return await subject_read(db, row)


async def update_subject(
    db: AsyncSession,
    actor: CurrentUser,
    exam_id: int,
    exam_subject_id: int,
    data: ExamSubjectUpdate,
) -> ExamSubjectRead:
    exam = await exam_or_404(db, exam_id)
    ensure_unlocked(exam)
    row = await exam_subject_or_404(db, exam, exam_subject_id)
    changes = dict(data.model_dump(exclude_unset=True).items())
    for required in ("max_marks", "pass_marks", "credit_hours", "sort_order"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    max_marks = changes.get("max_marks", row.max_marks)
    pass_marks = changes.get("pass_marks", row.pass_marks)
    if pass_marks > max_marks:
        raise ValidationFailed(
            "pass_marks must not exceed max_marks", details={"field": "pass_marks"}
        )
    if "max_marks" in changes:
        highest = (
            await db.execute(
                select(func.max(ExamMark.marks)).where(ExamMark.exam_subject_id == row.id)
            )
        ).scalar_one()
        if highest is not None and highest > max_marks:
            raise Conflict(
                f"Entered marks go up to {highest}; max_marks cannot be lower",
                code="marks_exceed_max",
            )
    before = audit.snapshot(row, SUBJECT_FIELDS)
    for field, value in changes.items():
        setattr(row, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "exam_subject",
        row.id,
        audit.diff(before, audit.snapshot(row, SUBJECT_FIELDS)),
    )
    await db.commit()
    return await subject_read(db, row)


async def delete_subject(
    db: AsyncSession, actor: CurrentUser, exam_id: int, exam_subject_id: int
) -> None:
    exam = await exam_or_404(db, exam_id)
    ensure_unlocked(exam)
    row = await exam_subject_or_404(db, exam, exam_subject_id)
    await delete_or_conflict(db, row, "Marks were entered for this subject; delete them first")
    await audit.record(db, actor, "delete", "exam_subject", exam_subject_id, {"exam_id": exam.id})
    await db.commit()


async def schedule(
    db: AsyncSession, year: AcademicYear, class_section_id: int | None, exam_id: int | None
) -> list[ScheduleRow]:
    stmt = (
        select(ExamSubject, Exam, ExamGroup)
        .join(Exam, Exam.id == ExamSubject.exam_id)
        .join(ExamGroup, ExamGroup.id == Exam.exam_group_id)
        .where(
            Exam.deleted_at.is_(None), Exam.academic_year_id == year.id, Exam.is_active.is_(True)
        )
        .order_by(ExamSubject.exam_date.nulls_last(), ExamSubject.start_time, ExamSubject.id)
    )
    if class_section_id:
        stmt = stmt.where(ExamSubject.class_section_id == class_section_id)
    if exam_id:
        stmt = stmt.where(ExamSubject.exam_id == exam_id)
    rows = []
    for subject, exam, group in (await db.execute(stmt)).all():
        read = await subject_read(db, subject)
        rows.append(
            ScheduleRow(**read.model_dump(), exam_name=exam.name, exam_group_name=group.name)
        )
    return rows


# --- Exam students -------------------------------------------------------------------------


async def student_rows(
    db: AsyncSession, exam_id: int, class_section_id: int | None = None
) -> list[tuple[ExamStudent, Enrollment, Student]]:
    stmt = (
        select(ExamStudent, Enrollment, Student)
        .join(Enrollment, Enrollment.id == ExamStudent.enrollment_id)
        .join(Student, Student.id == Enrollment.student_id)
        .where(ExamStudent.exam_id == exam_id, Student.deleted_at.is_(None))
        .order_by(Enrollment.roll_no.nulls_last(), Student.first_name, Student.id)
    )
    if class_section_id:
        # Multi-class students attend the class-section with their primary enrollment.
        extra = await students_service.multi_class_enrollment_ids(db, class_section_id)
        stmt = stmt.where(
            or_(Enrollment.class_section_id == class_section_id, Enrollment.id.in_(extra))
            if extra
            else Enrollment.class_section_id == class_section_id
        )
    return [(r[0], r[1], r[2]) for r in (await db.execute(stmt)).all()]


def _student_read(
    es: ExamStudent, enrollment: Enrollment, student: Student, labels: dict[int, str]
) -> ExamStudentRead:
    return ExamStudentRead(
        id=es.id,
        exam_id=es.exam_id,
        enrollment_id=enrollment.id,
        student_id=student.id,
        admission_no=student.admission_no,
        full_name=student.full_name,
        class_section_id=enrollment.class_section_id,
        class_section_label=labels.get(enrollment.class_section_id, ""),
        roll_no=enrollment.roll_no,
        exam_roll_no=es.exam_roll_no,
        teacher_remark=es.teacher_remark,
        rank=es.rank,
    )


async def _labels(db: AsyncSession, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = (await db.execute(select(ClassSection).where(ClassSection.id.in_(ids)))).scalars()
    return {cs.id: cs.label for cs in rows}


async def list_students(
    db: AsyncSession, exam_id: int, class_section_id: int | None
) -> list[ExamStudentRead]:
    exam = await exam_or_404(db, exam_id)
    rows = await student_rows(db, exam.id, class_section_id)
    labels = await _labels(db, {e.class_section_id for _, e, _ in rows})
    return [_student_read(es, e, s, labels) for es, e, s in rows]


async def assign_students(
    db: AsyncSession, actor: CurrentUser, exam_id: int, data: ExamStudentsAssign
) -> AssignResult:
    exam = await exam_or_404(db, exam_id)
    ensure_unlocked(exam)
    await class_section_or_404(db, data.class_section_id)
    # Active members of the class-section, including multi-class students.
    members = await students_service.list_class_section_members(
        db, data.class_section_id, exam.academic_year_id
    )
    eligible = {e.id for e, _ in members}
    wanted = eligible if data.enrollment_ids is None else set(data.enrollment_ids)
    invalid = wanted - eligible
    if invalid:
        raise ValidationFailed(
            "Some students are not active in this class section and academic year",
            code="not_enrolled",
            details={"enrollment_ids": sorted(invalid)},
        )
    existing = set(
        (
            await db.execute(
                select(ExamStudent.enrollment_id).where(ExamStudent.exam_id == exam.id)
            )
        ).scalars()
    )
    added = sorted(wanted - existing)
    for enrollment_id in added:
        db.add(ExamStudent(exam_id=exam.id, enrollment_id=enrollment_id))
    await db.flush()
    if added:
        await audit.record(
            db,
            actor,
            "assign_students",
            "exam",
            exam.id,
            {"class_section_id": data.class_section_id, "added": added},
        )
    await db.commit()
    total = len(await student_rows(db, exam.id, data.class_section_id))
    return AssignResult(added=len(added), total=total)


async def _exam_student_or_404(db: AsyncSession, exam: Exam, exam_student_id: int) -> ExamStudent:
    row = await db.get(ExamStudent, exam_student_id)
    if row is None or row.exam_id != exam.id:
        raise NotFound("Exam student not found")
    return row


async def update_student(
    db: AsyncSession,
    actor: CurrentUser,
    exam_id: int,
    exam_student_id: int,
    data: ExamStudentUpdate,
) -> ExamStudentRead:
    exam = await exam_or_404(db, exam_id)
    ensure_unlocked(exam)
    row = await _exam_student_or_404(db, exam, exam_student_id)
    before = audit.snapshot(row, ["exam_roll_no", "teacher_remark"])
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "exam_student",
        row.id,
        audit.diff(before, audit.snapshot(row, ["exam_roll_no", "teacher_remark"])),
    )
    await db.commit()
    enrollment = await db.get(Enrollment, row.enrollment_id)
    student = await db.get(Student, enrollment.student_id) if enrollment else None
    if enrollment is None or student is None:  # pragma: no cover - FKs
        raise NotFound("Exam student not found")
    return _student_read(row, enrollment, student, await _labels(db, {enrollment.class_section_id}))


async def remove_student(
    db: AsyncSession, actor: CurrentUser, exam_id: int, exam_student_id: int
) -> None:
    exam = await exam_or_404(db, exam_id)
    ensure_unlocked(exam)
    row = await _exam_student_or_404(db, exam, exam_student_id)
    await delete_or_conflict(db, row, "The student has marks in this exam; delete them first")
    await audit.record(
        db, actor, "remove_student", "exam", exam.id, {"exam_student_id": exam_student_id}
    )
    await db.commit()


# --- Print templates -----------------------------------------------------------------------

TEMPLATE_PERMS = {
    TemplateKind.ADMIT_CARD: "design_admit_card",
    TemplateKind.MARKSHEET: "design_marksheet",
}


def check_template_perm(actor: CurrentUser, kind: TemplateKind, action: str) -> None:
    resource = TEMPLATE_PERMS[kind]
    if not actor.has(resource, action):
        raise PermissionDenied(details={"required": f"{resource}:{action}"})


async def list_templates(
    db: AsyncSession, actor: CurrentUser, kind: TemplateKind | None
) -> list[TemplateRead]:
    kinds = [
        k
        for k in TemplateKind
        if (kind is None or k is kind) and actor.has(TEMPLATE_PERMS[k], "view")
    ]
    if not kinds:
        raise PermissionDenied()
    stmt = (
        select(ExamPrintTemplate)
        .where(ExamPrintTemplate.deleted_at.is_(None), ExamPrintTemplate.kind.in_(kinds))
        .order_by(ExamPrintTemplate.kind, ExamPrintTemplate.name)
    )
    return [TemplateRead.model_validate(t) for t in (await db.execute(stmt)).scalars()]


async def template_or_404(db: AsyncSession, template_id: int) -> ExamPrintTemplate:
    row = await db.get(ExamPrintTemplate, template_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Template not found")
    return row


async def _clear_default(db: AsyncSession, kind: TemplateKind, keep: int | None) -> None:
    stmt = select(ExamPrintTemplate).where(
        ExamPrintTemplate.kind == kind, ExamPrintTemplate.is_default.is_(True)
    )
    for row in (await db.execute(stmt)).scalars():
        if row.id != keep:
            row.is_default = False
    await db.flush()


async def create_template(
    db: AsyncSession, actor: CurrentUser, data: TemplateCreate
) -> TemplateRead:
    check_template_perm(actor, data.kind, "add")
    if data.is_default:
        await _clear_default(db, data.kind, None)
    row = ExamPrintTemplate(**data.model_dump())
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", "exam_print_template", row.id, data.model_dump())
    await db.commit()
    return TemplateRead.model_validate(row)


async def update_template(
    db: AsyncSession, actor: CurrentUser, template_id: int, data: TemplateUpdate
) -> TemplateRead:
    row = await template_or_404(db, template_id)
    check_template_perm(actor, row.kind, "edit")
    changes = dict(data.model_dump(exclude_unset=True).items())
    for field in (
        "name",
        "show_logo",
        "show_rank",
        "show_grade",
        "show_division",
        "show_teacher_remark",
        "is_default",
    ):
        if field in changes and changes[field] is None:
            changes.pop(field)
    if changes.get("is_default"):
        await _clear_default(db, row.kind, row.id)
    before = TemplateRead.model_validate(row).model_dump()
    for field, value in changes.items():
        setattr(row, field, value)
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "exam_print_template",
        row.id,
        audit.diff(before, TemplateRead.model_validate(row).model_dump()),
    )
    await db.commit()
    return TemplateRead.model_validate(row)


async def delete_template(db: AsyncSession, actor: CurrentUser, template_id: int) -> None:
    row = await template_or_404(db, template_id)
    check_template_perm(actor, row.kind, "delete")
    row.soft_delete()
    row.is_default = False
    await audit.record(db, actor, "delete", "exam_print_template", row.id, {"name": row.name})
    await db.commit()


# --- Seed defaults -------------------------------------------------------------------------

DEFAULT_SCALE_NAME = "Standard (A+ to E)"
DEFAULT_BANDS: tuple[tuple[str, str, str, str, str], ...] = (
    # (min, max, grade, grade point, remark)
    ("90.00", "100.00", "A+", "4.00", "Outstanding"),
    ("80.00", "89.99", "A", "3.60", "Excellent"),
    ("70.00", "79.99", "B+", "3.20", "Very good"),
    ("60.00", "69.99", "B", "2.80", "Good"),
    ("50.00", "59.99", "C+", "2.40", "Satisfactory"),
    ("40.00", "49.99", "C", "2.00", "Acceptable"),
    ("33.00", "39.99", "D", "1.60", "Pass"),
    ("0.00", "32.99", "E", "0.00", "Needs improvement"),
)


async def ensure_default_grading_scale(db: AsyncSession) -> bool:
    """Seed a validated default grading scale on a fresh install (only while the table is
    empty, so a scale the school deleted is not re-created). No commit. Returns True when
    created."""
    if (await db.execute(select(GradingScale.id).limit(1))).first() is not None:
        return False
    bands = [
        BandIn(
            min_percent=Decimal(lo),
            max_percent=Decimal(hi),
            grade=grade,
            grade_point=Decimal(point),
            remark=remark,
        )
        for lo, hi, grade, point, remark in DEFAULT_BANDS
    ]
    _check_bands(bands, require_points=True)
    db.add(
        GradingScale(
            name=DEFAULT_SCALE_NAME,
            description="Default scale created at installation; edit or replace it.",
            is_active=True,
            bands=_band_rows(bands),
        )
    )
    await db.flush()
    return True
