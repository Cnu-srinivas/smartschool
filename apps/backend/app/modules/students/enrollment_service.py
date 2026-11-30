"""Enrollments (student x academic year x class-section) and the promotion workflow.

Promotion rules (legacy ``Stdtransfer`` with its quirks fixed, docs/20 §7):
- preview first: lists active students of the source class-section/year with what already
  exists in the target year;
- per student: ``promote`` (new enrollment in the target class-section), ``repeat`` (new
  enrollment in the *same* class-section, next year) or ``leave`` (no new enrollment; the
  source enrollment is marked ``left``);
- the source enrollment is never deleted: it becomes ``promoted`` (promote/repeat) or
  ``left``; history (fees, attendance, exams) stays attached to it;
- everything runs in one transaction: any conflict aborts the whole batch;
- idempotent: re-sending the same request changes nothing and reports ``unchanged``.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import delete_or_conflict
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.modules.academic_years.models import AcademicYear
from app.modules.core_students.models import Enrollment, EnrollmentStatus
from app.modules.students import repository as repo
from app.modules.students.schemas import (
    EnrollmentCreate,
    EnrollmentInfo,
    EnrollmentUpdate,
    PromotionAction,
    PromotionCandidate,
    PromotionOutcome,
    PromotionPreview,
    PromotionRequest,
    PromotionResult,
    PromotionScope,
)
from app.modules.students.service import (
    check_roll_no,
    enrollment_info,
    get_student_or_404,
    validate_class_section,
)


async def history(db: AsyncSession, student_id: int) -> list[EnrollmentInfo]:
    student = await get_student_or_404(db, student_id)
    return [enrollment_info(e, y.name) for e, y in await repo.enrollment_history(db, student.id)]


async def _year_or_422(db: AsyncSession, year_id: int, field: str) -> AcademicYear:
    year = await db.get(AcademicYear, year_id)
    if year is None:
        raise ValidationFailed("Academic year not found", details={"field": field})
    return year


async def _enrollment_or_404(db: AsyncSession, enrollment_id: int) -> Enrollment:
    enrollment = await db.get(Enrollment, enrollment_id)
    if enrollment is None or await repo.get_student(db, enrollment.student_id) is None:
        raise NotFound("Enrollment not found")
    return enrollment


async def create_enrollment(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, data: EnrollmentCreate
) -> EnrollmentInfo:
    student = await get_student_or_404(db, data.student_id)
    cs = await validate_class_section(db, data.class_section_id)
    existing = await repo.enrollment_for(db, student.id, year.id)
    if existing is not None:
        raise Conflict(
            f"{student.full_name} is already enrolled in {existing.class_section.label} "
            f"for {year.name}",
            code="already_enrolled",
            details={"enrollment_id": existing.id},
        )
    await check_roll_no(db, year.id, cs.id, data.roll_no)
    enrollment = Enrollment(
        student_id=student.id,
        academic_year_id=year.id,
        class_section_id=cs.id,
        roll_no=data.roll_no,
        enrolled_on=data.enrolled_on or date.today(),
    )
    db.add(enrollment)
    await db.flush()
    await db.refresh(enrollment, attribute_names=["class_section"])
    await audit.record(
        db,
        actor,
        "create",
        "enrollment",
        enrollment.id,
        {"student_id": student.id, "class_section": cs.label, "year": year.name},
    )
    await db.commit()
    return enrollment_info(enrollment, year.name)


async def update_enrollment(
    db: AsyncSession, actor: CurrentUser, enrollment_id: int, data: EnrollmentUpdate
) -> EnrollmentInfo:
    enrollment = await _enrollment_or_404(db, enrollment_id)
    changes = data.model_dump(exclude_unset=True)
    if "class_section_id" in changes and changes["class_section_id"] is None:
        changes.pop("class_section_id")
    if "status" in changes and changes["status"] is None:
        changes.pop("status")
    target_cs = changes.get("class_section_id", enrollment.class_section_id)
    if "class_section_id" in changes:
        await validate_class_section(db, target_cs)
    if "roll_no" in changes and changes["roll_no"] == "":
        changes["roll_no"] = None
    roll = changes.get("roll_no", enrollment.roll_no)
    if "class_section_id" in changes or "roll_no" in changes:
        await check_roll_no(db, enrollment.academic_year_id, target_cs, roll, enrollment.id)
    status = changes.get("status")
    if status is EnrollmentStatus.LEFT and "left_on" not in changes:
        changes["left_on"] = date.today()
    if status is EnrollmentStatus.ACTIVE:
        changes["left_on"] = None
    before = audit.snapshot(enrollment, changes)
    for key, value in changes.items():
        setattr(enrollment, key, value)
    await db.flush()
    await db.refresh(enrollment, attribute_names=["class_section"])
    await audit.record(
        db,
        actor,
        "update",
        "enrollment",
        enrollment.id,
        audit.diff(before, audit.snapshot(enrollment, before)),
    )
    await db.commit()
    year = await db.get(AcademicYear, enrollment.academic_year_id)
    return enrollment_info(enrollment, year.name if year else None)


async def delete_enrollment(db: AsyncSession, actor: CurrentUser, enrollment_id: int) -> None:
    """Remove a mistaken enrollment. Refused as soon as anything (fees, attendance, ...)
    references it: history is never deleted."""
    enrollment = await _enrollment_or_404(db, enrollment_id)
    info = {
        "student_id": enrollment.student_id,
        "academic_year_id": enrollment.academic_year_id,
        "class_section_id": enrollment.class_section_id,
    }
    await delete_or_conflict(
        db, enrollment, "This enrollment has records (fees, attendance, exams, ...) and is kept"
    )
    await audit.record(db, actor, "delete", "enrollment", enrollment_id, info)
    await db.commit()


# --- Promotion ----------------------------------------------------------------------------


async def _scope(db: AsyncSession, scope: PromotionScope) -> tuple[Any, Any, Any, Any]:
    from_year = await _year_or_422(db, scope.from_academic_year_id, "from_academic_year_id")
    to_year = await _year_or_422(db, scope.to_academic_year_id, "to_academic_year_id")
    from_cs = await validate_class_section(db, scope.from_class_section_id)
    to_cs = await validate_class_section(db, scope.to_class_section_id)
    return from_year, to_year, from_cs, to_cs


def _expected_cs(action: PromotionAction, from_cs_id: int, to_cs_id: int) -> int | None:
    if action is PromotionAction.PROMOTE:
        return to_cs_id
    if action is PromotionAction.REPEAT:
        return from_cs_id
    return None


async def preview(db: AsyncSession, scope: PromotionScope) -> PromotionPreview:
    from_year, to_year, from_cs, to_cs = await _scope(db, scope)
    sources = await repo.promotion_sources(db, from_year.id, from_cs.id)
    targets = await repo.enrollments_for_year(db, to_year.id, [s.id for _, s in sources])
    candidates = []
    for enrollment, student in sources:
        target = targets.get(student.id)
        processed = enrollment.status is not EnrollmentStatus.ACTIVE or target is not None
        suggested = PromotionAction.PROMOTE
        if target is not None and target.class_section_id == from_cs.id:
            suggested = PromotionAction.REPEAT
        candidates.append(
            PromotionCandidate(
                student_id=student.id,
                admission_no=student.admission_no,
                full_name=student.full_name,
                roll_no=enrollment.roll_no,
                enrollment_id=enrollment.id,
                enrollment_status=enrollment.status,
                target_enrollment=enrollment_info(target, to_year.name) if target else None,
                already_processed=processed,
                suggested_action=suggested,
            )
        )
    return PromotionPreview(
        from_academic_year_id=from_year.id,
        to_academic_year_id=to_year.id,
        from_class_section=from_cs.label,
        to_class_section=to_cs.label,
        candidates=candidates,
    )


async def promote(db: AsyncSession, actor: CurrentUser, data: PromotionRequest) -> PromotionResult:
    from_year, to_year, from_cs, to_cs = await _scope(db, data)
    ids = [item.student_id for item in data.students]
    sources = {
        s.id: e
        for e, s in await repo.promotion_sources(db, from_year.id, from_cs.id)
        if s.id in ids
    }
    targets = await repo.enrollments_for_year(db, to_year.id, ids)

    problems: list[dict[str, Any]] = []
    for item in data.students:
        if item.student_id not in sources:
            problems.append(
                {"student_id": item.student_id, "message": "Not enrolled in the source class"}
            )
            continue
        source = sources[item.student_id]
        target = targets.get(item.student_id)
        expected = _expected_cs(item.action, from_cs.id, to_cs.id)
        if item.action is PromotionAction.LEAVE:
            if target is not None:
                problems.append(
                    {
                        "student_id": item.student_id,
                        "message": "Already enrolled in the target year; cannot mark as left",
                    }
                )
            elif source.status is EnrollmentStatus.PROMOTED:
                problems.append(
                    {"student_id": item.student_id, "message": "Already promoted from this class"}
                )
        elif source.status is EnrollmentStatus.LEFT:
            problems.append(
                {"student_id": item.student_id, "message": "Already marked as left this class"}
            )
        elif target is not None and target.class_section_id != expected:
            problems.append(
                {
                    "student_id": item.student_id,
                    "message": f"Already enrolled in {target.class_section.label} "
                    f"for {to_year.name}",
                }
            )
    # roll numbers: unique among the batch and against existing target enrollments
    by_cs: dict[int, set[str]] = {}
    for item in data.students:
        expected = _expected_cs(item.action, from_cs.id, to_cs.id)
        if expected is None or not item.roll_no or item.student_id in targets:
            continue
        taken = by_cs.setdefault(expected, await repo.roll_nos_in(db, to_year.id, expected))
        if item.roll_no in taken:
            problems.append(
                {"student_id": item.student_id, "message": f"Roll number {item.roll_no} is taken"}
            )
        taken.add(item.roll_no)
    if problems:
        raise Conflict(
            "Promotion refused; nothing was changed",
            code="promotion_conflict",
            details={"students": problems},
        )

    outcomes: list[PromotionOutcome] = []
    today = date.today()
    for item in data.students:
        source = sources[item.student_id]
        target = targets.get(item.student_id)
        expected = _expected_cs(item.action, from_cs.id, to_cs.id)
        if item.action is PromotionAction.LEAVE:
            if source.status is EnrollmentStatus.LEFT:
                outcomes.append(
                    PromotionOutcome(
                        student_id=item.student_id,
                        action=item.action,
                        result="unchanged",
                        new_enrollment_id=None,
                    )
                )
                continue
            source.status = EnrollmentStatus.LEFT
            source.left_on = today
            outcomes.append(
                PromotionOutcome(
                    student_id=item.student_id,
                    action=item.action,
                    result="applied",
                    new_enrollment_id=None,
                )
            )
            continue
        assert expected is not None  # noqa: S101 - promote/repeat always have a target
        applied = False
        if target is None:
            target = Enrollment(
                student_id=item.student_id,
                academic_year_id=to_year.id,
                class_section_id=expected,
                roll_no=item.roll_no or None,
                enrolled_on=to_year.start_date if to_year.start_date > today else today,
            )
            db.add(target)
            applied = True
        if source.status is not EnrollmentStatus.PROMOTED:
            source.status = EnrollmentStatus.PROMOTED
            source.left_on = None
            applied = True
        await db.flush()
        outcomes.append(
            PromotionOutcome(
                student_id=item.student_id,
                action=item.action,
                result="applied" if applied else "unchanged",
                new_enrollment_id=target.id,
            )
        )
    applied_count = sum(1 for o in outcomes if o.result == "applied")
    if applied_count:
        await audit.record(
            db,
            actor,
            "promote",
            "enrollment",
            None,
            {
                "from_year": from_year.name,
                "to_year": to_year.name,
                "from_class_section": from_cs.label,
                "to_class_section": to_cs.label,
                "students": {o.student_id: o.action for o in outcomes if o.result == "applied"},
            },
        )
    await db.commit()
    return PromotionResult(
        applied=applied_count, unchanged=len(outcomes) - applied_count, outcomes=outcomes
    )
