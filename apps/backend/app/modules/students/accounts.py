"""Student and parent login accounts (through ``users.service.create_user``).

Fixes legacy quirk #1: passwords are random, hashed (Argon2) and returned **once** to the
admin who created them; they are never stored in clear, shown again or emailed. "Send
credentials" emails the username and a single-use set-password link instead (the
communications ``login_credential`` event, see ``send_credentials``), after the caller's
commit. Accounts are created with ``must_change_password``.
"""

from __future__ import annotations

import re
import secrets
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.deps import CurrentUser
from app.core.errors import NotFound
from app.modules.auth import repository as auth_repo
from app.modules.core_students.models import Guardian, Student
from app.modules.students import repository as repo
from app.modules.students.schemas import Credential
from app.modules.users import repository as users_repo
from app.modules.users import service as users_service
from app.modules.users.models import User, UserType
from app.workers.queue import JobQueue

_LETTERS = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ"
_DIGITS = "23456789"


def generate_password() -> str:
    """Random password that satisfies the policy (letters + digits, min length)."""
    length = max(12, get_settings().password_min_length)
    chars = [secrets.choice(_LETTERS) for _ in range(length - 3)]
    chars += [secrets.choice(_DIGITS) for _ in range(3)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9._-]", "", value.lower())


async def unique_username(db: AsyncSession, base: str) -> str:
    base = _slug(base)[:90]
    if not base or not base[0].isalnum():
        base = f"u{base}"
    base = base.ljust(3, "0")
    candidate, n = base, 1
    while await users_repo.username_taken(db, candidate):
        n += 1
        candidate = f"{base}-{n}"
    return candidate


async def _free_email(db: AsyncSession, email: str | None) -> str | None:
    if not email:
        return None
    return None if await users_repo.email_taken(db, email) else email


def _mail_target(send: bool, to: str | None) -> str | None:
    """The address the set-password link will go to (``None`` = not sent)."""
    return to if send and to else None


async def send_credentials(
    db: AsyncSession,
    queue: JobQueue | None,
    actor: CurrentUser,
    credentials: list[Credential],
) -> None:
    """After the caller's commit: email a set-password link (``login_credential``) to every
    credential marked with ``emailed_to``. Never raises; ``emailed_to`` is cleared for
    accounts whose message could not be queued."""
    from app.modules.communications.service import send_credential_links

    wanted = [c for c in credentials if c.emailed_to]
    if not wanted:
        return
    results = await send_credential_links(db, queue, actor, [c.user_id for c in wanted])
    for c in wanted:
        result = results.get(c.user_id)
        if result is None or not result.queued:
            c.emailed_to = None


async def ensure_student_login(
    db: AsyncSession,
    actor: CurrentUser | None,
    student: Student,
    *,
    send: bool = False,
) -> Credential:
    existing = await repo.student_login(db, student.id)
    if existing is not None:
        return Credential(
            kind="student",
            user_id=existing.id,
            username=existing.username,
            password=None,
            created=False,
        )
    password = generate_password()
    user = await users_service.create_user(
        db,
        actor,
        username=await unique_username(db, student.admission_no),
        password=password,
        user_type=UserType.STUDENT,
        email=await _free_email(db, student.email),
        student_id=student.id,
        must_change_password=True,
    )
    emailed = _mail_target(send, student.email)
    return Credential(
        kind="student",
        user_id=user.id,
        username=user.username,
        password=password,
        created=True,
        emailed_to=emailed,
    )


async def ensure_parent_login(
    db: AsyncSession,
    actor: CurrentUser | None,
    guardian: Guardian,
    first_child: Student,
    *,
    send: bool = False,
) -> Credential:
    existing = await repo.guardian_login(db, guardian.id)
    if existing is not None:
        return Credential(
            kind="parent",
            user_id=existing.id,
            username=existing.username,
            password=None,
            created=False,
        )
    password = generate_password()
    user = await users_service.create_user(
        db,
        actor,
        username=await unique_username(db, f"p{first_child.admission_no}"),
        password=password,
        user_type=UserType.PARENT,
        email=await _free_email(db, guardian.guardian_email),
        guardian_id=guardian.id,
        must_change_password=True,
    )
    emailed = _mail_target(send, guardian.guardian_email)
    return Credential(
        kind="parent",
        user_id=user.id,
        username=user.username,
        password=password,
        created=True,
        emailed_to=emailed,
    )


async def reset_login_password(
    db: AsyncSession,
    actor: CurrentUser,
    student: Student,
    target: Literal["student", "parent"],
    *,
    send: bool = False,
) -> Credential:
    user: User | None
    email: str | None
    if target == "student":
        user, email = await repo.student_login(db, student.id), student.email
    else:
        guardian = await repo.primary_guardian(db, student.id)
        user = await repo.guardian_login(db, guardian.id) if guardian else None
        email = guardian.guardian_email if guardian else None
    if user is None:
        raise NotFound(f"This student has no {target} login")
    password = generate_password()
    users_service.set_password(user, password, must_change=True)
    await auth_repo.revoke_all_for_user(db, user.id, "password_reset_by_admin")
    await audit.record(
        db, actor, "reset_password", "user", user.id, {"by_admin": True, "student_id": student.id}
    )
    emailed = _mail_target(send, email)
    return Credential(
        kind=target,
        user_id=user.id,
        username=user.username,
        password=password,
        created=False,
        emailed_to=emailed,
    )


async def deactivate_login(db: AsyncSession, user: User | None, reason: str) -> None:
    if user is None or not user.is_active:
        return
    user.is_active = False
    await auth_repo.revoke_all_for_user(db, user.id, reason)
