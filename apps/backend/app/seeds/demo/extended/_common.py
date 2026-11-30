"""Helpers shared by the extended demo seeders (actors, uploads, generated files).

Actors are real users loaded from the database and wrapped in :class:`CurrentUser`, so the
module services see the same object a request would give them (permissions, audit actor).
"""

from __future__ import annotations

import io
import struct
import zlib
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import Headers

from app.core.config import get_settings
from app.core.deps import CurrentUser, effective_permissions
from app.core.storage import Storage, create_storage
from app.modules.academic_years.models import AcademicYear
from app.modules.roles.models import Role
from app.modules.users.models import User
from app.seeds.demo.context import DemoContext

# --- Actors --------------------------------------------------------------------------------


async def actor_for(db: AsyncSession, user_id: int) -> CurrentUser:
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError(f"demo user {user_id} not found")
    await db.refresh(user, attribute_names=["role"])
    if user.role is not None:
        await db.refresh(user.role, attribute_names=["permissions"])
    return CurrentUser(user=user, permissions=effective_permissions(user))


async def admin_actor(db: AsyncSession, ctx: DemoContext) -> CurrentUser:
    """A superadmin (the one the base seeds create), else ``demo.admin``. Only the id is
    cached (objects expire when a failed seeder rolls back)."""
    cached = ctx.refs.get("_ext.admin_user_id")
    if isinstance(cached, int):
        return await actor_for(db, cached)
    user_id = await db.scalar(
        select(User.id)
        .join(Role, Role.id == User.role_id)
        .where(Role.is_superadmin.is_(True), User.is_active.is_(True), User.deleted_at.is_(None))
        .order_by(User.id)
        .limit(1)
    )
    if user_id is None:
        user_id = ctx.user("demo.admin").user_id
    ctx.refs["_ext.admin_user_id"] = user_id
    return await actor_for(db, user_id)


async def demo_actor(db: AsyncSession, ctx: DemoContext, username: str) -> CurrentUser:
    return await actor_for(db, ctx.user(username).user_id)


async def staff_actor(db: AsyncSession, ctx: DemoContext, role: str) -> CurrentUser:
    """The first demo login of a staff role (``Teacher``, ``Librarian``...), else the admin."""
    for u in ctx.users:
        if u.user_type == "staff" and u.role == role:
            return await actor_for(db, u.user_id)
    return await admin_actor(db, ctx)


def has_user(ctx: DemoContext, username: str) -> bool:
    return any(u.username == username for u in ctx.users)


async def current_year(db: AsyncSession, ctx: DemoContext) -> AcademicYear:
    year = await db.get(AcademicYear, ctx.academic_year_id)
    if year is None:
        raise LookupError("current academic year missing from the demo context")
    return year


# --- Infrastructure handed over by the runner (never overridden here) -------------------------


def storage(ctx: DemoContext) -> Storage:
    existing = ctx.refs.get("storage")
    if existing is not None:
        return existing  # type: ignore[no-any-return]
    created = create_storage(get_settings())
    ctx.refs["storage"] = created
    return created


def queue(ctx: DemoContext) -> Any:
    """The runner's job queue if it put one in ``ctx.refs["queue"]``; ``None`` lets the
    services use the configured default (console email/SMS in dev)."""
    return ctx.refs.get("queue")


# --- Dates ---------------------------------------------------------------------------------


def days(ctx: DemoContext, offset: int) -> date:
    return ctx.today + timedelta(days=offset)


def at(day: date, hour: int = 9, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=UTC)


def school_days_back(ctx: DemoContext, count: int) -> list[date]:
    """The last ``count`` weekdays before today (oldest first)."""
    out: list[date] = []
    day = ctx.today
    while len(out) < count:
        day -= timedelta(days=1)
        if day.weekday() < 5:
            out.append(day)
    return sorted(out)


# --- Generated files (in memory) ---------------------------------------------------------------


def upload(name: str, data: bytes, content_type: str) -> UploadFile:
    return UploadFile(
        file=io.BytesIO(data),
        filename=name,
        size=len(data),
        headers=Headers({"content-type": content_type}),
    )


def png_bytes(width: int = 8, height: int = 8, rgb: tuple[int, int, int] = (40, 90, 160)) -> bytes:
    """A tiny valid PNG (solid colour) built with zlib only."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        body = kind + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body))

    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def pdf_bytes(title: str, lines: list[str] | None = None) -> bytes:
    """A one-page valid PDF with a few lines of Helvetica text."""
    text_lines = [title, *(lines or [])]

    def esc(value: str) -> str:
        safe = value.encode("latin-1", "replace").decode("latin-1")
        return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    ops = ["BT", "/F1 16 Tf", "72 760 Td"]
    for i, line in enumerate(text_lines):
        if i == 1:
            ops.append("/F1 11 Tf")
        ops.append(f"({esc(line)}) Tj")
        ops.append("0 -18 Td")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out.getvalue()


def text_bytes(*lines: str) -> bytes:
    return ("\n".join(lines) + "\n").encode()


async def student_login(
    db: AsyncSession, student_id: int, *, create: bool = False, ctx: DemoContext | None = None
) -> CurrentUser | None:
    """The portal account of a student. With ``create`` a missing one is made through the
    students module (random password, never shown or sent: it is only used to act as the
    student, e.g. to take an online exam)."""
    user = await db.scalar(
        select(User).where(User.student_id == student_id, User.deleted_at.is_(None)).limit(1)
    )
    if user is None and create and ctx is not None:
        from app.modules.core_students.models import Student
        from app.modules.students.accounts import ensure_student_login

        student = await db.get(Student, student_id)
        if student is None:
            return None
        cred = await ensure_student_login(db, await admin_actor(db, ctx), student, send=False)
        await db.commit()
        user = await db.get(User, cred.user_id)
    if user is None or not user.is_active:
        return None
    return CurrentUser(user=user, permissions=effective_permissions(user))


def clamp_to_year(day: date, year: AcademicYear) -> date:
    return min(max(day, year.start_date), year.end_date)
