"""Authentication: login, refresh-token rotation, logout, password reset/change, ``/me``.

Security properties (fixing docs/03 section 10 and docs/fixes/02):
- Argon2 hashes; unknown users still run a hash verification (constant-ish timing).
- One generic error for unknown user / wrong password (no enumeration); account state is
  only revealed after a correct password.
- Failed logins are throttled per (username, IP) and all attempts per IP (Redis).
- Refresh tokens are opaque, stored as SHA-256, rotated on every use; replaying a rotated
  token (outside a short grace window for concurrent tabs) revokes the whole family.
- Reset tokens are single-use, hashed, expire (default 1 h); forgot-password always answers
  202 whether or not the account exists.
- Password changes/resets revoke refresh tokens, and access tokens issued earlier stop
  working (``password_changed_at`` check in ``get_current_user``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import CurrentUser, effective_permissions
from app.core.errors import PermissionDenied, RateLimited, Unauthorized, ValidationFailed
from app.core.ownership import guardian_student_ids
from app.core.rate_limit import RateLimiter
from app.core.security import (
    burn_password_check,
    create_access_token,
    generate_opaque_token,
    hash_token,
    verify_and_update_password,
    verify_password,
)
from app.modules.academic_years.models import AcademicYear
from app.modules.academic_years.schemas import AcademicYearBrief
from app.modules.auth import repository as repo
from app.modules.auth.models import PasswordResetToken, RefreshToken
from app.modules.auth.schemas import ChildRead, MeRead, TokenResponse
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, Guardian, Student
from app.modules.roles.schemas import RoleBrief
from app.modules.settings import repository as settings_repo
from app.modules.user_logs.models import LoginResult
from app.modules.user_logs.service import record_login
from app.modules.users import repository as users_repo
from app.modules.users.models import User, UserType
from app.modules.users.service import ensure_password_ok, set_password
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)

INVALID_CREDENTIALS = "Invalid username or password"
REFRESH_REUSE_GRACE = timedelta(seconds=10)


@dataclass(frozen=True, slots=True)
class ClientInfo:
    ip: str | None
    user_agent: str | None


@dataclass(frozen=True, slots=True)
class AuthResult:
    user: User
    access_token: str
    expires_in: int
    refresh_token: str


# --- Account state -------------------------------------------------------------------------


async def ensure_can_login(db: AsyncSession, user: User) -> None:
    """Raise ``PermissionDenied(account_disabled)`` when the account may not sign in."""
    disabled = PermissionDenied("This account is disabled", code="account_disabled")
    if not user.is_active or user.deleted_at is not None:
        raise disabled
    if user.user_type is UserType.STAFF and user.staff_id is not None:
        staff = await db.get(Staff, user.staff_id)
        if staff is None or not staff.is_active or staff.deleted_at is not None:
            raise disabled
    if user.user_type is UserType.STAFF and user.role is not None and not user.role.is_active:
        raise disabled
    if user.user_type in (UserType.STUDENT, UserType.PARENT):
        row = await settings_repo.get(db)
        panel_open = (
            (
                row.student_panel_login
                if user.user_type is UserType.STUDENT
                else row.parent_panel_login
            )
            if row
            else True
        )
        if not panel_open:
            raise PermissionDenied("Portal login is currently disabled", code="portal_disabled")
    if user.user_type is UserType.STUDENT and user.student_id is not None:
        student = await db.get(Student, user.student_id)
        if student is None or not student.is_active or student.deleted_at is not None:
            raise disabled


# --- Tokens --------------------------------------------------------------------------------


def _new_refresh_token(user: User, family_id: str, client: ClientInfo) -> tuple[RefreshToken, str]:
    raw = generate_opaque_token()
    settings = get_settings()
    token = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw),
        family_id=family_id,
        expires_at=utcnow() + timedelta(days=settings.refresh_token_expire_days),
        created_ip=client.ip,
        user_agent=(client.user_agent or "")[:512] or None,
    )
    return token, raw


def _issue(
    db: AsyncSession, user: User, family_id: str, client: ClientInfo
) -> tuple[AuthResult, RefreshToken]:
    token, raw = _new_refresh_token(user, family_id, client)
    db.add(token)
    access, expires_in = create_access_token(user.id)
    result = AuthResult(user=user, access_token=access, expires_in=expires_in, refresh_token=raw)
    return result, token


# --- Login ---------------------------------------------------------------------------------


def _fail_key(identifier: str, ip: str | None) -> str:
    return f"login:fail:{identifier.lower()}:{ip or 'unknown'}"


async def _log_attempt(
    db: AsyncSession, identifier: str, result: LoginResult, user: User | None, client: ClientInfo
) -> None:
    """Login history (Reports -> User Log); never blocks the login."""
    await record_login(
        db,
        identifier=identifier,
        result=result,
        user=user,
        ip=client.ip,
        user_agent=client.user_agent,
    )


async def login(
    db: AsyncSession, limiter: RateLimiter, identifier: str, password: str, client: ClientInfo
) -> AuthResult:
    settings = get_settings()
    await limiter.enforce(
        f"login:ip:{client.ip or 'unknown'}", settings.login_ip_max_per_minute, 60
    )
    fail_key = _fail_key(identifier, client.ip)
    lock = await limiter.peek(fail_key, settings.login_max_attempts, settings.login_lockout_seconds)
    if not lock.allowed:
        await _log_attempt(db, identifier, LoginResult.LOCKED, None, client)
        await db.commit()
        raise RateLimited(
            "Too many failed login attempts. Try again later.", retry_after=lock.retry_after
        )

    user = await repo.find_user_for_login(db, identifier)
    valid, new_hash = (False, None)
    if user is None:
        burn_password_check(password)
    else:
        valid, new_hash = verify_and_update_password(password, user.password_hash)
    if user is None or not valid:
        await limiter.record(fail_key, settings.login_lockout_seconds)
        await audit.record(
            db, None, "login_failed", "user", user.id if user else None, {"username": identifier}
        )
        await _log_attempt(db, identifier, LoginResult.INVALID_CREDENTIALS, user, client)
        await db.commit()
        raise Unauthorized(INVALID_CREDENTIALS, code="invalid_credentials")

    try:
        await ensure_can_login(db, user)
    except PermissionDenied:
        await _log_attempt(db, identifier, LoginResult.DISABLED, user, client)
        await db.commit()
        raise
    await limiter.reset(fail_key)
    if new_hash:
        user.password_hash = new_hash
    user.last_login_at = utcnow()
    result, _ = _issue(db, user, uuid.uuid4().hex, client)
    await audit.record(db, user, "login", "user", user.id)
    await _log_attempt(db, identifier, LoginResult.SUCCESS, user, client)
    await db.commit()
    return result


async def refresh(db: AsyncSession, raw_token: str | None, client: ClientInfo) -> AuthResult:
    invalid = Unauthorized("Session expired, please log in again", code="invalid_refresh_token")
    if not raw_token:
        raise invalid
    token = await repo.get_refresh_token_for_update(db, hash_token(raw_token))
    if token is None:
        raise invalid
    now = utcnow()
    if token.revoked_at is not None:
        within_grace = (
            token.revoked_reason == "rotated" and now - token.revoked_at <= REFRESH_REUSE_GRACE
        )
        if not within_grace:
            if token.revoked_reason == "rotated":
                logger.warning("refresh_token_reuse", user_id=token.user_id, family=token.family_id)
                await repo.revoke_family(db, token.family_id, "reuse_detected")
                await db.commit()
            raise invalid
    if token.expires_at <= now:
        raise invalid
    user = await users_repo.get(db, token.user_id)
    if user is None:
        raise invalid
    try:
        await ensure_can_login(db, user)
    except PermissionDenied as exc:
        raise invalid from exc
    result, new_token = _issue(db, user, token.family_id, client)
    await db.flush()
    if token.revoked_at is None:
        token.revoked_at = now
        token.revoked_reason = "rotated"
    token.replaced_by_id = new_token.id
    await db.commit()
    return result


async def logout(db: AsyncSession, raw_token: str | None) -> None:
    if not raw_token:
        return
    token = await repo.get_refresh_token_for_update(db, hash_token(raw_token))
    if token is None:
        return
    await repo.revoke_family(db, token.family_id, "logout")
    user = await users_repo.get(db, token.user_id)
    await audit.record(db, user, "logout", "user", token.user_id)
    await db.commit()


# --- /me -----------------------------------------------------------------------------------


async def _children(db: AsyncSession, guardian_id: int, year_id: int | None) -> list[ChildRead]:
    student_ids = await guardian_student_ids(db, guardian_id)
    if not student_ids:
        return []
    students = (
        (await db.execute(select(Student).where(Student.id.in_(student_ids)).order_by(Student.id)))
        .scalars()
        .all()
    )
    enrollments: dict[int, Enrollment] = {}
    if year_id is not None:
        stmt = select(Enrollment).where(
            Enrollment.student_id.in_(student_ids), Enrollment.academic_year_id == year_id
        )
        enrollments = {e.student_id: e for e in (await db.execute(stmt)).scalars()}
    children = []
    for student in students:
        enrollment = enrollments.get(student.id)
        children.append(
            ChildRead(
                student_id=student.id,
                full_name=student.full_name,
                class_section_label=enrollment.class_section.label if enrollment else None,
                enrollment_id=enrollment.id if enrollment else None,
            )
        )
    return children


async def build_me(db: AsyncSession, user: User) -> MeRead:
    settings_row = await settings_repo.get(db)
    year_id = settings_row.current_academic_year_id if settings_row else None
    year = await db.get(AcademicYear, year_id) if year_id else None
    names = await users_repo.full_names(db, [user])
    children = (
        await _children(db, user.guardian_id, year_id)
        if user.user_type is UserType.PARENT and user.guardian_id
        else []
    )
    return MeRead(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=names[user.id],
        user_type=user.user_type.value,
        role=RoleBrief.model_validate(user.role) if user.role else None,
        permissions=sorted(effective_permissions(user)),
        children=children,
        student_id=user.student_id if user.user_type is UserType.STUDENT else None,
        staff_id=user.staff_id if user.user_type is UserType.STAFF else None,
        academic_year=AcademicYearBrief.model_validate(year) if year else None,
        must_change_password=user.must_change_password,
    )


async def token_response(db: AsyncSession, result: AuthResult) -> TokenResponse:
    return TokenResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        user=await build_me(db, result.user),
    )


# --- Password reset / change -----------------------------------------------------------------


async def _email_for(db: AsyncSession, user: User) -> str | None:
    if user.email:
        return user.email
    if user.staff_id:
        staff = await db.get(Staff, user.staff_id)
        return staff.email if staff else None
    if user.student_id:
        student = await db.get(Student, user.student_id)
        return student.email if student else None
    if user.guardian_id:
        guardian = await db.get(Guardian, user.guardian_id)
        return guardian.guardian_email if guardian else None
    return None


async def _school_name(db: AsyncSession) -> str:
    row = await settings_repo.get(db)
    return row.name if row else get_settings().default_school_name


async def request_password_reset(
    db: AsyncSession, limiter: RateLimiter, queue: JobQueue, identifier: str, client: ClientInfo
) -> None:
    """Always succeeds from the caller's point of view (no account enumeration)."""
    settings = get_settings()
    per_hour = settings.password_reset_max_per_hour
    await limiter.enforce(f"pwreset:ip:{client.ip or 'unknown'}", per_hour * 4, 3600)
    ident_status = await limiter.hit(f"pwreset:id:{identifier.lower()}", per_hour, 3600)
    if not ident_status.allowed:
        return
    user = await repo.find_user_for_login(db, identifier)
    if user is None or not user.is_active:
        return
    email = await _email_for(db, user)
    if not email:
        logger.info("password_reset_no_email", user_id=user.id)
        return
    now = utcnow()
    await repo.invalidate_reset_tokens(db, user.id, now)
    raw = generate_opaque_token(32)
    lifetime = settings.password_reset_token_expire_minutes
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=now + timedelta(minutes=lifetime),
            requested_ip=client.ip,
        )
    )
    await audit.record(db, None, "password_reset_requested", "user", user.id)
    await db.commit()
    names = await users_repo.full_names(db, [user])
    try:
        await queue.enqueue(
            "send_email",
            to=[email],
            template="password_reset",
            context={
                "name": names[user.id],
                "username": user.username,
                "school_name": await _school_name(db),
                "reset_url": f"{settings.frontend_url.rstrip('/')}/reset-password?token={raw}",
                "expires_minutes": lifetime,
            },
        )
    except Exception:
        logger.exception("password_reset_email_enqueue_failed", user_id=user.id)


async def _notify_password_changed(db: AsyncSession, queue: JobQueue, user: User) -> None:
    email = await _email_for(db, user)
    if not email:
        return
    names = await users_repo.full_names(db, [user])
    try:
        await queue.enqueue(
            "send_email",
            to=[email],
            template="password_changed",
            context={
                "name": names[user.id],
                "username": user.username,
                "school_name": await _school_name(db),
            },
        )
    except Exception:
        logger.exception("password_changed_email_enqueue_failed", user_id=user.id)


async def reset_password(db: AsyncSession, queue: JobQueue, raw: str, new_password: str) -> None:
    invalid = ValidationFailed(
        "This reset link is invalid or has expired", code="invalid_reset_token"
    )
    token = await repo.get_reset_token_for_update(db, hash_token(raw))
    now = utcnow()
    if token is None or token.used_at is not None or token.expires_at <= now:
        raise invalid
    user = await users_repo.get(db, token.user_id)
    if user is None or not user.is_active:
        raise invalid
    ensure_password_ok(new_password, user.username)
    set_password(user, new_password)
    await repo.invalidate_reset_tokens(db, user.id, now)
    await repo.revoke_all_for_user(db, user.id, "password_reset")
    await audit.record(db, user, "password_reset", "user", user.id)
    await db.commit()
    await _notify_password_changed(db, queue, user)


async def change_password(
    db: AsyncSession,
    queue: JobQueue,
    current: CurrentUser,
    current_password: str,
    new_password: str,
    client: ClientInfo,
) -> AuthResult:
    user = current.user
    if not verify_password(current_password, user.password_hash):
        raise ValidationFailed(
            "Current password is incorrect",
            code="invalid_password",
            details={"field": "current_password"},
        )
    if current_password == new_password:
        raise ValidationFailed(
            "New password must differ from the current one", details={"field": "new_password"}
        )
    ensure_password_ok(new_password, user.username)
    set_password(user, new_password)
    await repo.revoke_all_for_user(db, user.id, "password_changed")
    result, _ = _issue(db, user, uuid.uuid4().hex, client)
    await audit.record(db, user, "change_password", "user", user.id)
    await db.commit()
    await _notify_password_changed(db, queue, user)
    return result


__all__ = [
    "AuthResult",
    "ClientInfo",
    "build_me",
    "change_password",
    "ensure_can_login",
    "login",
    "logout",
    "refresh",
    "request_password_reset",
    "reset_password",
    "token_response",
]
