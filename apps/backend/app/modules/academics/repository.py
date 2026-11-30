"""Queries for the academics module (no business rules)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.pagination import like_pattern
from app.modules.academics.models import (
    ClassTeacher,
    SubjectGroup,
    SubjectGroupClassSection,
    TimetableEntry,
)
from app.modules.core_academics.models import (
    ClassSection,
    SchoolClass,
    Section,
    Subject,
    SubjectType,
)
from app.modules.core_staff.models import Staff


def _ilike(column: Any, term: str) -> Any:
    return column.ilike(like_pattern(term), escape="\\")


# --- Classes / sections ----------------------------------------------------------------


def classes_stmt(search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(SchoolClass).where(SchoolClass.deleted_at.is_(None))
    if search:
        stmt = stmt.where(_ilike(SchoolClass.name, search))
    if is_active is not None:
        stmt = stmt.where(SchoolClass.is_active.is_(is_active))
    return stmt


def sections_stmt(search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(Section).where(Section.deleted_at.is_(None))
    if search:
        stmt = stmt.where(_ilike(Section.name, search))
    if is_active is not None:
        stmt = stmt.where(Section.is_active.is_(is_active))
    return stmt


async def get_class(db: AsyncSession, class_id: int) -> SchoolClass | None:
    obj = await db.get(SchoolClass, class_id)
    return None if obj is None or obj.deleted_at is not None else obj


async def get_section(db: AsyncSession, section_id: int) -> Section | None:
    obj = await db.get(Section, section_id)
    return None if obj is None or obj.deleted_at is not None else obj


async def class_name_taken(db: AsyncSession, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(SchoolClass.id).where(
        func.lower(SchoolClass.name) == name.lower(), SchoolClass.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(SchoolClass.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def section_name_taken(db: AsyncSession, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(Section.id).where(
        func.lower(Section.name) == name.lower(), Section.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(Section.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def class_sections_of_class(db: AsyncSession, class_id: int) -> list[ClassSection]:
    stmt = select(ClassSection).where(ClassSection.class_id == class_id).order_by(ClassSection.id)
    return list((await db.execute(stmt)).scalars())


async def class_sections_of_section(db: AsyncSession, section_id: int) -> list[ClassSection]:
    stmt = select(ClassSection).where(ClassSection.section_id == section_id)
    return list((await db.execute(stmt)).scalars())


async def class_sections_by_class(
    db: AsyncSession, class_ids: Iterable[int]
) -> dict[int, list[ClassSection]]:
    ids = list(class_ids)
    out: dict[int, list[ClassSection]] = {i: [] for i in ids}
    if not ids:
        return out
    stmt = (
        select(ClassSection)
        .join(Section, Section.id == ClassSection.section_id)
        .where(ClassSection.class_id.in_(ids), Section.deleted_at.is_(None))
        .order_by(Section.name)
    )
    for cs in (await db.execute(stmt)).scalars():
        out[cs.class_id].append(cs)
    return out


def class_section_options_stmt(
    search: str | None, class_id: int | None, is_active: bool | None
) -> Select[Any]:
    klass = aliased(SchoolClass)
    sec = aliased(Section)
    stmt = (
        select(ClassSection, klass, sec)
        .join(klass, klass.id == ClassSection.class_id)
        .join(sec, sec.id == ClassSection.section_id)
        .where(klass.deleted_at.is_(None), sec.deleted_at.is_(None))
    )
    if class_id is not None:
        stmt = stmt.where(ClassSection.class_id == class_id)
    if is_active is not None:
        both = (
            klass.is_active.is_(True) & sec.is_active.is_(True) & ClassSection.is_active.is_(True)
        )
        stmt = stmt.where(both if is_active else ~both)
    if search:
        stmt = stmt.where(
            _ilike(klass.name, search)
            | _ilike(sec.name, search)
            | _ilike(klass.name + " - " + sec.name, search)
        )
    return stmt.order_by(klass.sort_order, klass.name, sec.name)


async def get_class_section(db: AsyncSession, cs_id: int) -> ClassSection | None:
    cs = await db.get(ClassSection, cs_id)
    if cs is None or cs.school_class.deleted_at is not None or cs.section.deleted_at is not None:
        return None
    return cs


async def get_class_sections(db: AsyncSession, ids: Iterable[int]) -> dict[int, ClassSection]:
    wanted = list(ids)
    if not wanted:
        return {}
    stmt = select(ClassSection).where(ClassSection.id.in_(wanted))
    return {
        cs.id: cs
        for cs in (await db.execute(stmt)).scalars()
        if cs.school_class.deleted_at is None and cs.section.deleted_at is None
    }


# --- Subjects ----------------------------------------------------------------------------


def subjects_stmt(
    search: str | None, subject_type: SubjectType | None, is_active: bool | None
) -> Select[Any]:
    stmt = select(Subject).where(Subject.deleted_at.is_(None))
    if search:
        stmt = stmt.where(_ilike(Subject.name, search) | _ilike(Subject.code, search))
    if subject_type is not None:
        stmt = stmt.where(Subject.type == subject_type)
    if is_active is not None:
        stmt = stmt.where(Subject.is_active.is_(is_active))
    return stmt


async def get_subject(db: AsyncSession, subject_id: int) -> Subject | None:
    obj = await db.get(Subject, subject_id)
    return None if obj is None or obj.deleted_at is not None else obj


async def get_subjects(db: AsyncSession, ids: Iterable[int]) -> dict[int, Subject]:
    wanted = list(ids)
    if not wanted:
        return {}
    stmt = select(Subject).where(Subject.id.in_(wanted), Subject.deleted_at.is_(None))
    return {s.id: s for s in (await db.execute(stmt)).scalars()}


async def subject_conflict(
    db: AsyncSession, field: str, value: str, exclude_id: int | None
) -> bool:
    column = Subject.name if field == "name" else Subject.code
    stmt = select(Subject.id).where(
        func.lower(column) == value.lower(), Subject.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(Subject.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


# --- Subject groups ----------------------------------------------------------------------


def subject_groups_stmt(search: str | None, year_id: int, class_section_id: int | None):
    stmt = select(SubjectGroup).where(
        SubjectGroup.deleted_at.is_(None), SubjectGroup.academic_year_id == year_id
    )
    if search:
        stmt = stmt.where(_ilike(SubjectGroup.name, search))
    if class_section_id is not None:
        stmt = stmt.where(
            SubjectGroup.id.in_(
                select(SubjectGroupClassSection.subject_group_id).where(
                    SubjectGroupClassSection.class_section_id == class_section_id
                )
            )
        )
    return stmt


async def get_subject_group(db: AsyncSession, group_id: int) -> SubjectGroup | None:
    obj = await db.get(SubjectGroup, group_id)
    return None if obj is None or obj.deleted_at is not None else obj


async def group_name_taken(
    db: AsyncSession, year_id: int, name: str, exclude_id: int | None
) -> bool:
    stmt = select(SubjectGroup.id).where(
        SubjectGroup.academic_year_id == year_id,
        func.lower(SubjectGroup.name) == name.lower(),
        SubjectGroup.deleted_at.is_(None),
    )
    if exclude_id is not None:
        stmt = stmt.where(SubjectGroup.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def class_section_group_links(
    db: AsyncSession, year_id: int, cs_ids: Iterable[int]
) -> list[SubjectGroupClassSection]:
    ids = list(cs_ids)
    if not ids:
        return []
    stmt = select(SubjectGroupClassSection).where(
        SubjectGroupClassSection.academic_year_id == year_id,
        SubjectGroupClassSection.class_section_id.in_(ids),
    )
    return list((await db.execute(stmt)).scalars())


async def group_for_class_section(
    db: AsyncSession, year_id: int, cs_id: int
) -> SubjectGroup | None:
    stmt = (
        select(SubjectGroup)
        .join(
            SubjectGroupClassSection, SubjectGroupClassSection.subject_group_id == SubjectGroup.id
        )
        .where(
            SubjectGroupClassSection.academic_year_id == year_id,
            SubjectGroupClassSection.class_section_id == cs_id,
            SubjectGroup.deleted_at.is_(None),
        )
    )
    return (await db.execute(stmt.limit(1))).scalar_one_or_none()


# --- Staff / class teachers --------------------------------------------------------------


def staff_options_stmt(search: str | None, include_inactive: bool) -> Select[Any]:
    stmt = select(Staff).where(Staff.deleted_at.is_(None))
    if not include_inactive:
        stmt = stmt.where(Staff.is_active.is_(True))
    if search:
        stmt = stmt.where(
            _ilike(Staff.first_name, search)
            | _ilike(Staff.last_name, search)
            | _ilike(Staff.employee_id, search)
        )
    return stmt.order_by(Staff.first_name, Staff.last_name, Staff.id)


async def get_staff(db: AsyncSession, staff_id: int) -> Staff | None:
    obj = await db.get(Staff, staff_id)
    return None if obj is None or obj.deleted_at is not None else obj


async def get_staff_many(db: AsyncSession, ids: Iterable[int]) -> dict[int, Staff]:
    wanted = list(ids)
    if not wanted:
        return {}
    stmt = select(Staff).where(Staff.id.in_(wanted), Staff.deleted_at.is_(None))
    return {s.id: s for s in (await db.execute(stmt)).scalars()}


def class_teachers_stmt(
    year_id: int, class_section_id: int | None, staff_id: int | None
) -> Select[Any]:
    klass = aliased(SchoolClass)
    sec = aliased(Section)
    stmt = (
        select(ClassTeacher)
        .join(ClassSection, ClassSection.id == ClassTeacher.class_section_id)
        .join(klass, klass.id == ClassSection.class_id)
        .join(sec, sec.id == ClassSection.section_id)
        .join(Staff, Staff.id == ClassTeacher.staff_id)
        .where(ClassTeacher.academic_year_id == year_id)
    )
    if class_section_id is not None:
        stmt = stmt.where(ClassTeacher.class_section_id == class_section_id)
    if staff_id is not None:
        stmt = stmt.where(ClassTeacher.staff_id == staff_id)
    return stmt.order_by(klass.sort_order, klass.name, sec.name, Staff.first_name)


async def class_teacher_exists(db: AsyncSession, year_id: int, cs_id: int, staff_id: int) -> bool:
    stmt = select(ClassTeacher.id).where(
        ClassTeacher.academic_year_id == year_id,
        ClassTeacher.class_section_id == cs_id,
        ClassTeacher.staff_id == staff_id,
    )
    return (await db.execute(stmt.limit(1))).first() is not None


# --- Timetable ---------------------------------------------------------------------------


async def class_timetable(db: AsyncSession, year_id: int, cs_id: int) -> list[TimetableEntry]:
    stmt = (
        select(TimetableEntry)
        .where(
            TimetableEntry.academic_year_id == year_id,
            TimetableEntry.class_section_id == cs_id,
        )
        .order_by(TimetableEntry.day_of_week, TimetableEntry.start_time, TimetableEntry.id)
    )
    return list((await db.execute(stmt)).scalars())


async def staff_timetable(
    db: AsyncSession, year_id: int, staff_ids: Iterable[int], exclude_cs_id: int | None = None
) -> list[TimetableEntry]:
    ids = list(staff_ids)
    if not ids:
        return []
    stmt = select(TimetableEntry).where(
        TimetableEntry.academic_year_id == year_id, TimetableEntry.staff_id.in_(ids)
    )
    if exclude_cs_id is not None:
        stmt = stmt.where(TimetableEntry.class_section_id != exclude_cs_id)
    stmt = stmt.order_by(TimetableEntry.day_of_week, TimetableEntry.start_time)
    return list((await db.execute(stmt)).scalars())


async def room_timetable(
    db: AsyncSession, year_id: int, rooms: Iterable[str], exclude_cs_id: int
) -> list[TimetableEntry]:
    wanted = [r.lower() for r in rooms]
    if not wanted:
        return []
    stmt = select(TimetableEntry).where(
        TimetableEntry.academic_year_id == year_id,
        func.lower(TimetableEntry.room).in_(wanted),
        TimetableEntry.class_section_id != exclude_cs_id,
    )
    return list((await db.execute(stmt)).scalars())


async def timetable_uses_subjects(
    db: AsyncSession, year_id: int, cs_ids: Iterable[int], subject_ids: Iterable[int]
) -> bool:
    cs = list(cs_ids)
    subjects = list(subject_ids)
    if not cs or not subjects:
        return False
    stmt = select(TimetableEntry.id).where(
        TimetableEntry.academic_year_id == year_id,
        TimetableEntry.class_section_id.in_(cs),
        TimetableEntry.subject_id.in_(subjects),
    )
    return (await db.execute(stmt.limit(1))).first() is not None
