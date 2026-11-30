"""Lookups over the people core created (students, enrollments, staff), read-only."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Student
from app.seeds.demo.context import DemoContext


@dataclass(frozen=True, slots=True)
class Pupil:
    student_id: int
    enrollment_id: int
    class_section_id: int
    class_name: str
    section_name: str
    gender: str | None
    name: str


async def pupils(db: AsyncSession, ctx: DemoContext) -> list[Pupil]:
    """Every current enrollment from the context, in a stable order (cached in refs)."""
    cached = ctx.refs.get("_ext.pupils")
    if cached is not None:
        return list(cached)
    label = {cs_id: key for key, cs_id in ctx.class_section_ids.items()}
    pairs = [
        (cs_id, sid, eid)
        for cs_id, rows in sorted(ctx.students_by_class_section.items())
        for sid, eid in rows
    ]
    students = {
        s.id: s
        for s in (
            await db.scalars(select(Student).where(Student.id.in_([p[1] for p in pairs])))
        ).all()
    }
    out: list[Pupil] = []
    for cs_id, sid, eid in pairs:
        student = students.get(sid)
        if student is None or student.deleted_at is not None:
            continue
        class_name, section_name = label.get(cs_id, ("?", "?"))
        out.append(
            Pupil(
                student_id=sid,
                enrollment_id=eid,
                class_section_id=cs_id,
                class_name=class_name,
                section_name=section_name,
                gender=student.gender.value if student.gender else None,
                name=student.full_name,
            )
        )
    ctx.refs["_ext.pupils"] = tuple(out)
    return out


def pupil_of(rows: list[Pupil], student_id: int) -> Pupil | None:
    return next((p for p in rows if p.student_id == student_id), None)


def in_class(rows: list[Pupil], class_name: str, section: str | None = None) -> list[Pupil]:
    return [
        p
        for p in rows
        if p.class_name == class_name and (section is None or p.section_name == section)
    ]


def demo_student_id(ctx: DemoContext, username: str = "demo.student") -> int | None:
    for u in ctx.users:
        if u.username == username:
            return u.student_id
    return None


def demo_staff_id(ctx: DemoContext, username: str) -> int | None:
    for u in ctx.users:
        if u.username == username:
            return u.staff_id
    return None


async def all_staff(db: AsyncSession, ctx: DemoContext) -> list[Staff]:
    ids = sorted(
        {sid for ids in ctx.staff_ids_by_role.values() for sid in ids} | set(ctx.teacher_ids)
    )
    if not ids:
        return []
    return list((await db.scalars(select(Staff).where(Staff.id.in_(ids)).order_by(Staff.id))).all())


def class_section(ctx: DemoContext, class_name: str, section: str = "A") -> int | None:
    return ctx.class_section_ids.get((class_name, section))
