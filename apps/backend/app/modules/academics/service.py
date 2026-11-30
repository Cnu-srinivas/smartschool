"""Academics: classes, sections, subjects, subject groups, class teachers, timetable.

Rules (fixing legacy ACA-07/ACA-14 and docs/21 quirks):
- deletes never cascade: a class, section, class-section, subject or subject group that is
  referenced anywhere (enrollments, timetable, exams, ...) is refused with ``Conflict``;
- a class-section belongs to at most one subject group per academic year;
- the timetable is validated: end after start, no overlapping periods in a class-section,
  a teacher or room is never double-booked in the same academic year;
- timetable periods are updated in place (ids kept); removing a period that other modules
  reference (e.g. period attendance) is refused.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import repository as repo
from app.modules.academics.guards import ensure_unreferenced, hard_delete_or_conflict
from app.modules.academics.models import (
    ClassTeacher,
    SubjectGroup,
    SubjectGroupClassSection,
    SubjectGroupSubject,
    TimetableEntry,
)
from app.modules.academics.schemas import (
    ClassCreate,
    ClassRead,
    ClassSectionBrief,
    ClassSectionOption,
    ClassTeacherCreate,
    ClassTeacherRead,
    ClassUpdate,
    LabelRef,
    SectionCreate,
    SectionRead,
    SectionUpdate,
    StaffOption,
    SubjectCreate,
    SubjectGroupCreate,
    SubjectGroupRead,
    SubjectGroupUpdate,
    SubjectRead,
    SubjectUpdate,
    TimetableEntryInput,
    TimetableEntryRead,
    TimetableRead,
    TimetableSave,
)
from app.modules.core_academics.models import (
    ClassSection,
    SchoolClass,
    Section,
    Subject,
    SubjectType,
)
from app.modules.core_staff.models import Staff

DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _label(cs: ClassSection) -> LabelRef:
    return LabelRef(id=cs.id, label=cs.label)


# =========================================================================================
# Sections
# =========================================================================================

SECTION_SORT = {"name": Section.name, "id": Section.id}


async def list_sections(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[SectionRead]:
    stmt = apply_sort(
        repo.sections_stmt(params.search, is_active), params.sort, SECTION_SORT, [Section.name]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[SectionRead](
        items=[SectionRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_section_or_404(db: AsyncSession, section_id: int) -> Section:
    section = await repo.get_section(db, section_id)
    if section is None:
        raise NotFound("Section not found")
    return section


async def create_section(db: AsyncSession, actor: CurrentUser, data: SectionCreate) -> SectionRead:
    if await repo.section_name_taken(db, data.name):
        raise Conflict("A section with this name already exists", details={"field": "name"})
    section = Section(name=data.name, is_active=data.is_active)
    db.add(section)
    await db.flush()
    await audit.record(db, actor, "create", "section", section.id, data.model_dump())
    await db.commit()
    return SectionRead.model_validate(section)


async def update_section(
    db: AsyncSession, actor: CurrentUser, section_id: int, data: SectionUpdate
) -> SectionRead:
    section = await get_section_or_404(db, section_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("name") is None:
        changes.pop("name", None)
    elif await repo.section_name_taken(db, changes["name"], section.id):
        raise Conflict("A section with this name already exists", details={"field": "name"})
    if changes.get("is_active") is None:
        changes.pop("is_active", None)
    before = audit.snapshot(section, changes)
    for key, value in changes.items():
        setattr(section, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "section",
        section.id,
        audit.diff(before, audit.snapshot(section, before)),
    )
    await db.commit()
    return SectionRead.model_validate(section)


async def delete_section(db: AsyncSession, actor: CurrentUser, section_id: int) -> None:
    section = await get_section_or_404(db, section_id)
    for cs in await repo.class_sections_of_section(db, section.id):
        await hard_delete_or_conflict(
            db,
            ClassSection,
            cs.id,
            f"Section '{section.name}' is used by {cs.school_class.name} and has records "
            "(students, timetable, ...); it cannot be deleted",
            details={"class_section_id": cs.id},
        )
    section.soft_delete()
    await audit.record(db, actor, "delete", "section", section.id, {"name": section.name})
    await db.commit()


# =========================================================================================
# Classes
# =========================================================================================

CLASS_SORT = {"name": SchoolClass.name, "sort_order": SchoolClass.sort_order, "id": SchoolClass.id}


def _class_read(klass: SchoolClass, links: list[ClassSection]) -> ClassRead:
    return ClassRead(
        id=klass.id,
        name=klass.name,
        sort_order=klass.sort_order,
        is_active=klass.is_active,
        sections=[
            ClassSectionBrief(
                class_section_id=cs.id,
                section_id=cs.section_id,
                name=cs.section.name,
                is_active=cs.is_active,
            )
            for cs in links
            if cs.section.deleted_at is None
        ],
    )


async def list_classes(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[ClassRead]:
    stmt = apply_sort(
        repo.classes_stmt(params.search, is_active),
        params.sort,
        CLASS_SORT,
        [SchoolClass.sort_order, SchoolClass.name],
    )
    rows, total = await paginate(db, stmt, params)
    links = await repo.class_sections_by_class(db, [r.id for r in rows])
    return Page[ClassRead](
        items=[_class_read(r, links[r.id]) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_class_or_404(db: AsyncSession, class_id: int) -> SchoolClass:
    klass = await repo.get_class(db, class_id)
    if klass is None:
        raise NotFound("Class not found")
    return klass


async def read_class(db: AsyncSession, class_id: int) -> ClassRead:
    klass = await get_class_or_404(db, class_id)
    links = await repo.class_sections_by_class(db, [klass.id])
    return _class_read(klass, links[klass.id])


async def _validate_sections(db: AsyncSession, section_ids: list[int]) -> None:
    for sid in section_ids:
        if await repo.get_section(db, sid) is None:
            raise ValidationFailed(
                "Section not found", details={"field": "section_ids", "section_id": sid}
            )


async def _sync_sections(db: AsyncSession, klass: SchoolClass, wanted: list[int]) -> None:
    existing = {cs.section_id: cs for cs in await repo.class_sections_of_class(db, klass.id)}
    for section_id in wanted:
        if section_id not in existing:
            db.add(ClassSection(class_id=klass.id, section_id=section_id))
    for section_id, cs in existing.items():
        if section_id not in wanted:
            await hard_delete_or_conflict(
                db,
                ClassSection,
                cs.id,
                f"{cs.label} has records (students, subject groups, timetable, ...) "
                "and cannot be removed from the class",
                details={"class_section_id": cs.id},
            )
            db.expunge(cs)
    await db.flush()


async def create_class(db: AsyncSession, actor: CurrentUser, data: ClassCreate) -> ClassRead:
    if await repo.class_name_taken(db, data.name):
        raise Conflict("A class with this name already exists", details={"field": "name"})
    await _validate_sections(db, data.section_ids)
    klass = SchoolClass(name=data.name, sort_order=data.sort_order, is_active=data.is_active)
    db.add(klass)
    await db.flush()
    await _sync_sections(db, klass, data.section_ids)
    await audit.record(db, actor, "create", "class", klass.id, data.model_dump())
    await db.commit()
    return await read_class(db, klass.id)


async def update_class(
    db: AsyncSession, actor: CurrentUser, class_id: int, data: ClassUpdate
) -> ClassRead:
    klass = await get_class_or_404(db, class_id)
    changes = data.model_dump(exclude_unset=True)
    section_ids = changes.pop("section_ids", None)
    changes = {k: v for k, v in changes.items() if v is not None}
    if "name" in changes and await repo.class_name_taken(db, changes["name"], klass.id):
        raise Conflict("A class with this name already exists", details={"field": "name"})
    before = audit.snapshot(klass, changes)
    for key, value in changes.items():
        setattr(klass, key, value)
    diff = audit.diff(before, audit.snapshot(klass, before))
    if section_ids is not None:
        await _validate_sections(db, section_ids)
        old = sorted(cs.section_id for cs in await repo.class_sections_of_class(db, klass.id))
        await _sync_sections(db, klass, section_ids)
        if old != sorted(section_ids):
            diff["section_ids"] = {"from": old, "to": sorted(section_ids)}
    await audit.record(db, actor, "update", "class", klass.id, diff)
    await db.commit()
    return await read_class(db, klass.id)


async def delete_class(db: AsyncSession, actor: CurrentUser, class_id: int) -> None:
    klass = await get_class_or_404(db, class_id)
    for cs in await repo.class_sections_of_class(db, klass.id):
        await hard_delete_or_conflict(
            db,
            ClassSection,
            cs.id,
            f"Class '{klass.name}' has records ({cs.label}: students, subject groups, "
            "timetable, ...); it cannot be deleted",
            details={"class_section_id": cs.id},
        )
        db.expunge(cs)
    klass.soft_delete()
    await audit.record(db, actor, "delete", "class", klass.id, {"name": klass.name})
    await db.commit()


# --- Class-section lookup -----------------------------------------------------------------


async def list_class_sections(
    db: AsyncSession, params: PageParams, class_id: int | None, is_active: bool | None
) -> Page[ClassSectionOption]:
    stmt = repo.class_section_options_stmt(params.search, class_id, is_active)
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = [
        ClassSectionOption(
            id=cs.id,
            class_id=klass.id,
            section_id=sec.id,
            class_name=klass.name,
            section_name=sec.name,
            label=f"{klass.name} - {sec.name}",
            is_active=bool(cs.is_active and klass.is_active and sec.is_active),
        )
        for cs, klass, sec in rows
    ]
    return Page[ClassSectionOption](items=items, total=total, page=params.page, size=params.size)


async def get_class_section_or_error(
    db: AsyncSession, cs_id: int, *, field: str = "class_section_id", not_found: bool = False
) -> ClassSection:
    cs = await repo.get_class_section(db, cs_id)
    if cs is None:
        if not_found:
            raise NotFound("Class section not found")
        raise ValidationFailed("Class section not found", details={"field": field})
    return cs


# =========================================================================================
# Subjects
# =========================================================================================

SUBJECT_SORT = {"name": Subject.name, "code": Subject.code, "type": Subject.type, "id": Subject.id}


async def list_subjects(
    db: AsyncSession, params: PageParams, subject_type: SubjectType | None, is_active: bool | None
) -> Page[SubjectRead]:
    stmt = apply_sort(
        repo.subjects_stmt(params.search, subject_type, is_active),
        params.sort,
        SUBJECT_SORT,
        [Subject.name],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[SubjectRead](
        items=[SubjectRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_subject_or_404(db: AsyncSession, subject_id: int) -> Subject:
    subject = await repo.get_subject(db, subject_id)
    if subject is None:
        raise NotFound("Subject not found")
    return subject


async def _check_subject_unique(
    db: AsyncSession, name: str | None, code: str | None, exclude_id: int | None
) -> None:
    if name and await repo.subject_conflict(db, "name", name, exclude_id):
        raise Conflict("A subject with this name already exists", details={"field": "name"})
    if code and await repo.subject_conflict(db, "code", code, exclude_id):
        raise Conflict("A subject with this code already exists", details={"field": "code"})


async def create_subject(db: AsyncSession, actor: CurrentUser, data: SubjectCreate) -> SubjectRead:
    await _check_subject_unique(db, data.name, data.code, None)
    subject = Subject(**data.model_dump())
    db.add(subject)
    await db.flush()
    await audit.record(db, actor, "create", "subject", subject.id, data.model_dump())
    await db.commit()
    return SubjectRead.model_validate(subject)


async def update_subject(
    db: AsyncSession, actor: CurrentUser, subject_id: int, data: SubjectUpdate
) -> SubjectRead:
    subject = await get_subject_or_404(db, subject_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "type", "is_active"):
        if key in changes and changes[key] is None:
            changes.pop(key)
    await _check_subject_unique(db, changes.get("name"), changes.get("code"), subject.id)
    before = audit.snapshot(subject, changes)
    for key, value in changes.items():
        setattr(subject, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "subject",
        subject.id,
        audit.diff(before, audit.snapshot(subject, before)),
    )
    await db.commit()
    return SubjectRead.model_validate(subject)


async def delete_subject(db: AsyncSession, actor: CurrentUser, subject_id: int) -> None:
    subject = await get_subject_or_404(db, subject_id)
    await ensure_unreferenced(
        db,
        Subject,
        subject.id,
        f"Subject '{subject.name}' is used by subject groups, timetables or exams "
        "and cannot be deleted",
    )
    subject.soft_delete()
    await audit.record(db, actor, "delete", "subject", subject.id, {"name": subject.name})
    await db.commit()


# =========================================================================================
# Subject groups
# =========================================================================================

GROUP_SORT = {"name": SubjectGroup.name, "id": SubjectGroup.id}


def _group_read(group: SubjectGroup) -> SubjectGroupRead:
    return SubjectGroupRead(
        id=group.id,
        name=group.name,
        description=group.description,
        academic_year_id=group.academic_year_id,
        subjects=[SubjectRead.model_validate(link.subject) for link in group.subject_links],
        class_sections=[_label(link.class_section) for link in group.class_section_links],
    )


async def list_subject_groups(
    db: AsyncSession, params: PageParams, year: AcademicYear, class_section_id: int | None
) -> Page[SubjectGroupRead]:
    stmt = apply_sort(
        repo.subject_groups_stmt(params.search, year.id, class_section_id),
        params.sort,
        GROUP_SORT,
        [SubjectGroup.name],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[SubjectGroupRead](
        items=[_group_read(g) for g in rows], total=total, page=params.page, size=params.size
    )


async def get_group_or_404(db: AsyncSession, group_id: int) -> SubjectGroup:
    group = await repo.get_subject_group(db, group_id)
    if group is None:
        raise NotFound("Subject group not found")
    return group


async def read_subject_group(db: AsyncSession, group_id: int) -> SubjectGroupRead:
    return _group_read(await get_group_or_404(db, group_id))


async def _validate_group_members(
    db: AsyncSession,
    year_id: int,
    subject_ids: list[int] | None,
    cs_ids: list[int] | None,
    group_id: int | None,
) -> None:
    if subject_ids is not None:
        found = await repo.get_subjects(db, subject_ids)
        missing = [i for i in subject_ids if i not in found]
        if missing:
            raise ValidationFailed(
                "Subject not found", details={"field": "subject_ids", "missing": missing}
            )
    if cs_ids is not None:
        found_cs = await repo.get_class_sections(db, cs_ids)
        missing = [i for i in cs_ids if i not in found_cs]
        if missing:
            raise ValidationFailed(
                "Class section not found",
                details={"field": "class_section_ids", "missing": missing},
            )
        taken = [
            link
            for link in await repo.class_section_group_links(db, year_id, cs_ids)
            if link.subject_group_id != group_id
        ]
        if taken:
            labels = ", ".join(found_cs[link.class_section_id].label for link in taken)
            raise Conflict(
                f"Already in another subject group this year: {labels}",
                code="class_section_has_group",
                details={
                    "field": "class_section_ids",
                    "class_section_ids": [link.class_section_id for link in taken],
                },
            )


async def create_subject_group(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, data: SubjectGroupCreate
) -> SubjectGroupRead:
    if await repo.group_name_taken(db, year.id, data.name, None):
        raise Conflict(
            "A subject group with this name already exists this year", details={"field": "name"}
        )
    await _validate_group_members(db, year.id, data.subject_ids, data.class_section_ids, None)
    group = SubjectGroup(name=data.name, description=data.description, academic_year_id=year.id)
    db.add(group)
    await db.flush()
    db.add_all(
        SubjectGroupSubject(subject_group_id=group.id, subject_id=s) for s in data.subject_ids
    )
    db.add_all(
        SubjectGroupClassSection(
            subject_group_id=group.id, class_section_id=cs, academic_year_id=year.id
        )
        for cs in data.class_section_ids
    )
    await db.flush()
    await audit.record(
        db, actor, "create", "subject_group", group.id, {**data.model_dump(), "year": year.name}
    )
    await db.commit()
    await db.refresh(group, attribute_names=["subject_links", "class_section_links"])
    return _group_read(group)


async def update_subject_group(
    db: AsyncSession, actor: CurrentUser, group_id: int, data: SubjectGroupUpdate
) -> SubjectGroupRead:
    group = await get_group_or_404(db, group_id)
    changes = data.model_dump(exclude_unset=True)
    subject_ids = changes.pop("subject_ids", None)
    cs_ids = changes.pop("class_section_ids", None)
    if changes.get("name") is None:
        changes.pop("name", None)
    elif await repo.group_name_taken(db, group.academic_year_id, changes["name"], group.id):
        raise Conflict(
            "A subject group with this name already exists this year", details={"field": "name"}
        )
    await _validate_group_members(db, group.academic_year_id, subject_ids, cs_ids, group.id)
    before = audit.snapshot(group, changes)
    for key, value in changes.items():
        setattr(group, key, value)
    diff = audit.diff(before, audit.snapshot(group, before))

    current_cs = [link.class_section_id for link in group.class_section_links]
    kept_cs = cs_ids if cs_ids is not None else current_cs
    if subject_ids is not None:
        existing = {link.subject_id: link for link in group.subject_links}
        removed = [sid for sid in existing if sid not in subject_ids]
        if removed and await repo.timetable_uses_subjects(
            db, group.academic_year_id, kept_cs, removed
        ):
            raise Conflict(
                "A removed subject is used in the timetable of this group's classes; "
                "remove those periods first",
                code="in_use",
                details={"field": "subject_ids", "subject_ids": removed},
            )
        for sid in removed:
            await hard_delete_or_conflict(
                db,
                SubjectGroupSubject,
                existing[sid].id,
                "A removed subject has records (homework, lessons, ...) in this group",
                details={"field": "subject_ids", "subject_id": sid},
            )
        db.add_all(
            SubjectGroupSubject(subject_group_id=group.id, subject_id=s)
            for s in subject_ids
            if s not in existing
        )
        diff["subject_ids"] = {"from": sorted(existing), "to": sorted(subject_ids)}
    if cs_ids is not None:
        existing_cs = {link.class_section_id: link for link in group.class_section_links}
        for cs_id, link in existing_cs.items():
            if cs_id not in cs_ids:
                await hard_delete_or_conflict(
                    db,
                    SubjectGroupClassSection,
                    link.id,
                    "A removed class section has records in this group",
                    details={"field": "class_section_ids", "class_section_id": cs_id},
                )
        db.add_all(
            SubjectGroupClassSection(
                subject_group_id=group.id,
                class_section_id=cs,
                academic_year_id=group.academic_year_id,
            )
            for cs in cs_ids
            if cs not in existing_cs
        )
        diff["class_section_ids"] = {"from": sorted(existing_cs), "to": sorted(cs_ids)}
    await db.flush()
    await audit.record(db, actor, "update", "subject_group", group.id, diff)
    await db.commit()
    db.expire(group, ["subject_links", "class_section_links"])
    await db.refresh(group, attribute_names=["subject_links", "class_section_links"])
    return _group_read(group)


async def delete_subject_group(db: AsyncSession, actor: CurrentUser, group_id: int) -> None:
    group = await get_group_or_404(db, group_id)
    cs_ids = [link.class_section_id for link in group.class_section_links]
    subject_ids = [link.subject_id for link in group.subject_links]
    if await repo.timetable_uses_subjects(db, group.academic_year_id, cs_ids, subject_ids):
        raise Conflict(
            f"Subject group '{group.name}' is used by class timetables; clear them first",
            code="in_use",
        )
    for link in group.subject_links:
        await hard_delete_or_conflict(
            db, SubjectGroupSubject, link.id, f"Subject group '{group.name}' has records"
        )
    for cs_link in group.class_section_links:
        await hard_delete_or_conflict(
            db, SubjectGroupClassSection, cs_link.id, f"Subject group '{group.name}' has records"
        )
    group.soft_delete()
    await audit.record(db, actor, "delete", "subject_group", group.id, {"name": group.name})
    await db.commit()


# =========================================================================================
# Class teachers
# =========================================================================================


def _staff_option(staff: Staff) -> StaffOption:
    return StaffOption.model_validate(staff)


async def list_staff_options(
    db: AsyncSession, params: PageParams, include_inactive: bool
) -> Page[StaffOption]:
    rows, total = await paginate(
        db, repo.staff_options_stmt(params.search, include_inactive), params
    )
    return Page[StaffOption](
        items=[_staff_option(s) for s in rows], total=total, page=params.page, size=params.size
    )


def _class_teacher_read(row: ClassTeacher) -> ClassTeacherRead:
    return ClassTeacherRead(
        id=row.id,
        academic_year_id=row.academic_year_id,
        class_section=_label(row.class_section),
        staff=_staff_option(row.staff),
    )


async def list_class_teachers(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    class_section_id: int | None,
    staff_id: int | None,
) -> Page[ClassTeacherRead]:
    stmt = repo.class_teachers_stmt(year.id, class_section_id, staff_id)
    rows, total = await paginate(db, stmt, params)
    return Page[ClassTeacherRead](
        items=[_class_teacher_read(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def create_class_teacher(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, data: ClassTeacherCreate
) -> ClassTeacherRead:
    cs = await get_class_section_or_error(db, data.class_section_id)
    staff = await repo.get_staff(db, data.staff_id)
    if staff is None or not staff.is_active:
        raise ValidationFailed("Staff member not found or inactive", details={"field": "staff_id"})
    if await repo.class_teacher_exists(db, year.id, cs.id, staff.id):
        raise Conflict(
            f"{staff.full_name} is already a class teacher of {cs.label}",
            details={"field": "staff_id"},
        )
    row = ClassTeacher(academic_year_id=year.id, class_section_id=cs.id, staff_id=staff.id)
    db.add(row)
    await db.flush()
    await db.refresh(row, attribute_names=["class_section", "staff"])
    await audit.record(
        db,
        actor,
        "create",
        "class_teacher",
        row.id,
        {"class_section": cs.label, "staff_id": staff.id, "year": year.name},
    )
    await db.commit()
    return _class_teacher_read(row)


async def delete_class_teacher(db: AsyncSession, actor: CurrentUser, row_id: int) -> None:
    row = await db.get(ClassTeacher, row_id)
    if row is None:
        raise NotFound("Class teacher assignment not found")
    info = {"class_section_id": row.class_section_id, "staff_id": row.staff_id}
    await hard_delete_or_conflict(
        db, ClassTeacher, row.id, "This class teacher assignment is referenced by other records"
    )
    db.expunge(row)
    await audit.record(db, actor, "delete", "class_teacher", row_id, info)
    await db.commit()


# =========================================================================================
# Timetable
# =========================================================================================


def _entry_read(entry: TimetableEntry) -> TimetableEntryRead:
    return TimetableEntryRead(
        id=entry.id,
        academic_year_id=entry.academic_year_id,
        class_section=_label(entry.class_section),
        day_of_week=entry.day_of_week,
        start_time=entry.start_time,
        end_time=entry.end_time,
        subject=SubjectRead.model_validate(entry.subject),
        staff=_staff_option(entry.staff) if entry.staff else None,
        room=entry.room,
    )


async def read_class_timetable(db: AsyncSession, year: AcademicYear, cs_id: int) -> TimetableRead:
    cs = await get_class_section_or_error(db, cs_id, not_found=True)
    entries = await repo.class_timetable(db, year.id, cs.id)
    return TimetableRead(
        academic_year_id=year.id,
        class_section=_label(cs),
        entries=[_entry_read(e) for e in entries],
    )


async def class_timetable_subjects(
    db: AsyncSession, year: AcademicYear, cs_id: int
) -> list[SubjectRead]:
    """Subjects offered to a class-section: its subject group's, else every active subject."""
    cs = await get_class_section_or_error(db, cs_id, not_found=True)
    group = await repo.group_for_class_section(db, year.id, cs.id)
    if group is not None:
        return [SubjectRead.model_validate(link.subject) for link in group.subject_links]
    stmt = select(Subject).where(Subject.deleted_at.is_(None), Subject.is_active.is_(True))
    return [
        SubjectRead.model_validate(s)
        for s in (await db.execute(stmt.order_by(Subject.name))).scalars()
    ]


async def read_teacher_timetable(
    db: AsyncSession, year: AcademicYear, staff_id: int
) -> TimetableRead:
    staff = await repo.get_staff(db, staff_id)
    if staff is None:
        raise NotFound("Staff member not found")
    entries = await repo.staff_timetable(db, year.id, [staff.id])
    return TimetableRead(
        academic_year_id=year.id,
        staff=_staff_option(staff),
        entries=[_entry_read(e) for e in entries],
    )


def _overlaps(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    return a_start < b_end and b_start < a_end


def _slot(day: int, start: time, end: time) -> str:
    return f"{DAY_NAMES[day]} {start.strftime('%H:%M')}-{end.strftime('%H:%M')}"


async def _timetable_conflicts(
    db: AsyncSession, year_id: int, cs: ClassSection, entries: list[TimetableEntryInput]
) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    by_day: dict[int, list[tuple[int, TimetableEntryInput]]] = defaultdict(list)
    for index, entry in enumerate(entries):
        by_day[entry.day_of_week].append((index, entry))
    # 1. Overlaps inside this class-section, and teacher/room overlaps inside the payload.
    for items in by_day.values():
        for pos, (i, a) in enumerate(items):
            for j, b in items[pos + 1 :]:
                if not _overlaps(a.start_time, a.end_time, b.start_time, b.end_time):
                    continue
                conflicts.append(
                    {
                        "type": "class_overlap",
                        "index": j,
                        "other_index": i,
                        "message": "Periods overlap on "
                        + _slot(b.day_of_week, b.start_time, b.end_time),
                    }
                )
    # 2. Teacher double-booked in another class-section.
    staff_ids = {e.staff_id for e in entries if e.staff_id}
    others = await repo.staff_timetable(db, year_id, staff_ids, exclude_cs_id=cs.id)
    for index, entry in enumerate(entries):
        if not entry.staff_id:
            continue
        for other in others:
            if (
                other.staff_id == entry.staff_id
                and other.day_of_week == entry.day_of_week
                and _overlaps(entry.start_time, entry.end_time, other.start_time, other.end_time)
            ):
                name = other.staff.full_name if other.staff else "The teacher"
                conflicts.append(
                    {
                        "type": "teacher_double_booked",
                        "index": index,
                        "staff_id": entry.staff_id,
                        "class_section_id": other.class_section_id,
                        "entry_id": other.id,
                        "message": (
                            f"{name} already teaches {other.class_section.label} on "
                            f"{_slot(other.day_of_week, other.start_time, other.end_time)}"
                        ),
                    }
                )
    # 3. Room double-booked in another class-section.
    rooms = {e.room for e in entries if e.room}
    room_rows = await repo.room_timetable(db, year_id, rooms, cs.id)
    for index, entry in enumerate(entries):
        if not entry.room:
            continue
        for other in room_rows:
            if (
                (other.room or "").lower() == entry.room.lower()
                and other.day_of_week == entry.day_of_week
                and _overlaps(entry.start_time, entry.end_time, other.start_time, other.end_time)
            ):
                conflicts.append(
                    {
                        "type": "room_double_booked",
                        "index": index,
                        "room": entry.room,
                        "class_section_id": other.class_section_id,
                        "entry_id": other.id,
                        "message": (
                            f"Room {entry.room} is used by {other.class_section.label} on "
                            f"{_slot(other.day_of_week, other.start_time, other.end_time)}"
                        ),
                    }
                )
    return conflicts


async def save_class_timetable(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, cs_id: int, data: TimetableSave
) -> TimetableRead:
    cs = await get_class_section_or_error(db, cs_id, not_found=True)
    entries = data.entries
    allowed = {s.id for s in await class_timetable_subjects(db, year, cs.id)}
    subjects = await repo.get_subjects(db, {e.subject_id for e in entries})
    staff = await repo.get_staff_many(db, {e.staff_id for e in entries if e.staff_id})
    field_errors: list[dict[str, Any]] = []
    for index, entry in enumerate(entries):
        if entry.subject_id not in subjects or entry.subject_id not in allowed:
            field_errors.append(
                {
                    "loc": ["entries", index, "subject_id"],
                    "msg": "Subject is not offered to this class",
                }
            )
        if entry.staff_id and entry.staff_id not in staff:
            field_errors.append({"loc": ["entries", index, "staff_id"], "msg": "Staff not found"})
    if field_errors:
        raise ValidationFailed("Some periods are invalid", details=field_errors)

    current = {e.id: e for e in await repo.class_timetable(db, year.id, cs.id)}
    unknown = [e.id for e in entries if e.id is not None and e.id not in current]
    if unknown:
        raise ValidationFailed(
            "Some periods do not belong to this class timetable", details={"entry_ids": unknown}
        )
    conflicts = await _timetable_conflicts(db, year.id, cs, entries)
    if conflicts:
        raise Conflict(
            conflicts[0]["message"], code="timetable_conflict", details={"conflicts": conflicts}
        )

    kept_ids = {e.id for e in entries if e.id is not None}
    removed = [row for row_id, row in current.items() if row_id not in kept_ids]
    for row in removed:
        await hard_delete_or_conflict(
            db,
            TimetableEntry,
            row.id,
            f"The period {_slot(row.day_of_week, row.start_time, row.end_time)} has "
            "attendance or other records and cannot be removed",
            details={"entry_id": row.id},
        )
        db.expunge(row)
    # Defer overlap checks between old and new rows by updating in place.
    for entry in entries:
        values = entry.model_dump(exclude={"id"})
        if entry.id is not None:
            row = current[entry.id]
            for key, value in values.items():
                setattr(row, key, value)
        else:
            db.add(TimetableEntry(academic_year_id=year.id, class_section_id=cs.id, **values))
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "class_timetable",
        cs.id,
        {"year": year.name, "periods": len(entries), "removed": len(removed)},
    )
    await db.commit()
    for row in current.values():
        if row.id in kept_ids:
            await db.refresh(row, attribute_names=["subject", "staff"])
    return await read_class_timetable(db, year, cs.id)


# =========================================================================================
# Public helpers for other modules (homework, lesson plan); read-only
# =========================================================================================


async def offered_subjects(
    db: AsyncSession, year_id: int, cs_id: int
) -> tuple[int | None, list[Subject]]:
    """The subject group id (or ``None``) and the subjects offered to a class-section.

    Same rule as :func:`class_timetable_subjects`: a class-section with a subject group in
    the year offers that group's subjects, one without a group offers every active subject.
    """
    group = await repo.group_for_class_section(db, year_id, cs_id)
    if group is not None:
        subjects = [link.subject for link in group.subject_links if link.subject.deleted_at is None]
        return group.id, sorted(subjects, key=lambda s: s.name.lower())
    stmt = select(Subject).where(Subject.deleted_at.is_(None), Subject.is_active.is_(True))
    return None, list((await db.execute(stmt.order_by(Subject.name))).scalars())


async def get_timetable_entry(db: AsyncSession, entry_id: int) -> TimetableEntry | None:
    """One timetable period by id (lesson plans link to a period)."""
    return await db.get(TimetableEntry, entry_id)


async def class_timetable_entries(
    db: AsyncSession, year_id: int, cs_id: int
) -> list[TimetableEntry]:
    """Every period of a class-section's week (ordered by day and start time)."""
    return await repo.class_timetable(db, year_id, cs_id)


async def staff_timetable_entries(
    db: AsyncSession, year_id: int, staff_id: int
) -> list[TimetableEntry]:
    """Every period a staff member teaches in the year (ordered by day and start time)."""
    return await repo.staff_timetable(db, year_id, [staff_id])
