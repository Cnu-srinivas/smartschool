"""Helpers shared by the core demo seeders: actors, years, names, dates."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, effective_permissions
from app.modules.academic_years.models import AcademicYear
from app.modules.roles.models import Role
from app.modules.users.models import User
from app.seeds.demo.context import DemoContext

SCHOOL_NAME = "Green Valley Public School"
EMAIL_DOMAIN = "greenvalley.example"  # reserved TLD: never deliverable

# --- Actors --------------------------------------------------------------------------------


async def superadmin_actor(db: AsyncSession, ctx: DemoContext | None = None) -> CurrentUser:
    """The first active super admin (created by the base seeds); every core write is done
    as this account unless a scenario needs a specific demo user (e.g. self-service)."""
    if ctx is not None:
        cached = ctx.refs.get("_core.root_actor")
        if isinstance(cached, CurrentUser):
            return cached
    user = await db.scalar(
        select(User)
        .join(Role, Role.id == User.role_id)
        .where(Role.is_superadmin.is_(True), User.is_active.is_(True), User.deleted_at.is_(None))
        .order_by(User.id)
        .limit(1)
    )
    if user is None:
        raise RuntimeError("No active super admin: run the base seeds (python -m app.seeds) first")
    actor = CurrentUser(user=user, permissions=effective_permissions(user))
    if ctx is not None:
        ctx.refs["_core.root_actor"] = actor
    return actor


async def user_actor(db: AsyncSession, user_id: int) -> CurrentUser:
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError(f"user {user_id} not found")
    await db.refresh(user, attribute_names=["role"])
    if user.role is not None:
        await db.refresh(user.role, attribute_names=["permissions"])
    return CurrentUser(user=user, permissions=effective_permissions(user))


async def demo_actor(db: AsyncSession, ctx: DemoContext, username: str) -> CurrentUser:
    return await user_actor(db, ctx.user(username).user_id)


async def current_year(db: AsyncSession, ctx: DemoContext) -> AcademicYear:
    year = await db.get(AcademicYear, ctx.academic_year_id)
    assert year is not None  # noqa: S101 - set by seed_school
    return year


async def previous_year(db: AsyncSession, ctx: DemoContext) -> AcademicYear:
    year = await db.get(AcademicYear, ctx.previous_academic_year_id)
    assert year is not None  # noqa: S101 - set by seed_school
    return year


# --- Dates ---------------------------------------------------------------------------------

WEEKEND = (5, 6)  # Saturday, Sunday (matches the HR default and the attendance setting)


def school_days(end: date, count: int, *, skip: set[date] | None = None) -> list[date]:
    """The last ``count`` weekdays up to and including ``end`` (oldest first), skipping
    ``skip`` (holidays)."""
    days: list[date] = []
    day = end
    skip = skip or set()
    while len(days) < count:
        if day.weekday() not in WEEKEND and day not in skip:
            days.append(day)
        day -= timedelta(days=1)
    return sorted(days)


def weekday_on_or_before(day: date) -> date:
    while day.weekday() in WEEKEND:
        day -= timedelta(days=1)
    return day


def weekday_on_or_after(day: date) -> date:
    while day.weekday() in WEEKEND:
        day += timedelta(days=1)
    return day


def month_start(day: date) -> date:
    return day.replace(day=1)


def add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    return date(year, month, 1)


def money(value: float | int | str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


# --- Names ---------------------------------------------------------------------------------

BOY_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan", "Krishna",
    "Ishaan", "Shaurya", "Atharv", "Advik", "Pranav", "Advait", "Dhruv", "Kabir", "Ritvik",
    "Aarush", "Kian", "Darsh", "Veer", "Yuvan", "Rudra", "Arnav", "Laksh", "Om", "Parth",
    "Rehaan", "Samar", "Tanish", "Utkarsh", "Yash", "Zayan", "Neel", "Harsh", "Manav", "Rohan",
]  # fmt: skip
GIRL_NAMES = [
    "Saanvi", "Aanya", "Aadhya", "Aaradhya", "Ananya", "Pari", "Anika", "Navya", "Diya",
    "Myra", "Sara", "Ira", "Kiara", "Riya", "Avni", "Meera", "Prisha", "Tara", "Siya",
    "Ishita", "Kavya", "Nitya", "Aditi", "Shreya", "Vanya", "Zara", "Mahira", "Anvi",
    "Ritika", "Tanvi", "Nandini", "Esha", "Jiya", "Mira", "Sana", "Trisha", "Larissa", "Naina",
]  # fmt: skip
SURNAMES = [
    "Agarwal", "Bose", "Chopra", "Dutta", "Fernandes", "Ghosh", "Hegde", "Jain", "Kapoor",
    "Lal", "Mishra", "Naidu", "Pandey", "Rathore", "Sinha", "Thakur", "Upadhyay", "Vyas",
    "Wadhwa", "Bhatia", "Chatterjee", "D'Souza", "Goswami", "Kohli", "Mukherjee", "Patil",
    "Rastogi", "Sethi", "Tandon", "Venkatesh", "Ahluwalia", "Bajaj", "Dixit", "Gill",
    "Khanna", "Luthra", "Murthy", "Oberoi", "Prasad", "Shetty",
]  # fmt: skip
FATHER_NAMES = [
    "Rakesh", "Sunil", "Ajay", "Manish", "Rajiv", "Sandeep", "Vinod", "Ashok", "Naveen",
    "Prakash", "Ramesh", "Sanjeev", "Alok", "Hemant", "Nitin", "Pankaj", "Girish", "Mohan",
]  # fmt: skip
MOTHER_NAMES = [
    "Sunita", "Rekha", "Anjali", "Pooja", "Kavita", "Neelam", "Shalini", "Seema", "Rashmi",
    "Deepa", "Geeta", "Madhu", "Archana", "Vandana", "Smita", "Preeti", "Jyoti", "Nirmala",
]  # fmt: skip
OCCUPATIONS = [
    "Engineer", "Doctor", "Teacher", "Business owner", "Accountant", "Civil servant",
    "Shopkeeper", "Architect", "Nurse", "Pharmacist", "Bank officer", "Farmer", "Lawyer",
    "Software developer", "Homemaker", "Electrician",
]  # fmt: skip
STREETS = [
    "Lake View Road", "Gulmohar Lane", "Station Road", "Nehru Nagar", "MG Road", "Park Street",
    "Rose Garden Colony", "Sector 14", "Hill Top Avenue", "Riverside Enclave", "Old Mill Road",
    "Banyan Street",
]  # fmt: skip
CITY = "Greenfield"
STATE = "Karnataka"
RELIGIONS = ["Hindu", "Muslim", "Christian", "Sikh", "Jain", "Buddhist"]


def phone(rng: Any) -> str:
    return f"+91 9{rng.randint(100000000, 999999999)}"


def address(rng: Any) -> str:
    return f"{rng.randint(1, 240)}, {rng.choice(STREETS)}, {CITY} {rng.randint(560001, 560099)}"


def email_for(*parts: str) -> str:
    local = ".".join(p.lower().replace("'", "").replace(" ", "") for p in parts if p)
    return f"{local}@{EMAIL_DOMAIN}"


# --- Generated files -----------------------------------------------------------------------


def pdf_bytes(title: str) -> bytes:
    """A tiny valid one-page PDF (for bank slips and bills)."""
    text = title.replace("(", "[").replace(")", "]")[:80]
    stream = f"BT /F1 14 Tf 40 780 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n".encode()
    out += f"startxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def pdf_upload(filename: str, title: str) -> Any:
    import io

    from fastapi import UploadFile
    from starlette.datastructures import Headers

    data = pdf_bytes(title)
    return UploadFile(
        file=io.BytesIO(data),
        filename=filename,
        size=len(data),
        headers=Headers({"content-type": "application/pdf"}),
    )
