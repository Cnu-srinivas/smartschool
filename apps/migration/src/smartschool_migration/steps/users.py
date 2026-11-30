"""Step ``users``: login accounts for staff, students and parents.

Passwords:

- Staff (``staff.password``) are PHP ``password_hash`` bcrypt values. They are copied only
  when the backend's hasher can verify bcrypt (then the login's ``verify_and_update``
  re-hashes them to Argon2 on first use). Otherwise, and for any non-bcrypt value, the account
  gets an unusable password and ``must_change_password``.
- Students and parents (``users.password``) are legacy plain text. The column is **never
  selected**: the account gets an unusable password and ``must_change_password``, and
  ``migrate report`` lists it for a set-password link.

Reruns never touch the password of an account that has been used (``last_login_at`` or
``password_changed_at`` set): a password set through a link survives a rerun.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select

from smartschool_migration import convert as cv
from smartschool_migration.backend import legacy_bcrypt_supported, unusable_password_hash
from smartschool_migration.context import Context
from smartschool_migration.steps.common import pairs

STEP = "users"
PLAN = [
    ("staff (+ staff_roles)", "users (staff)", "bcrypt kept only if the backend verifies it"),
    ("users role=student", "users (student)", "no password migrated; set-password link"),
    ("users role=parent", "users (parent)", "linked to the family (guardian) record"),
]

_BCRYPT = re.compile(r"^\$2[abxy]\$\d{2}\$[A-Za-z0-9./]{53}$")


async def run(ctx: Context) -> None:
    from app.modules.users.models import User

    taken_usernames = {
        name: int(i)
        for name, i in await ctx.session.execute(select(func.lower(User.username), User.id))
    }
    taken_emails = {
        e: int(i)
        for e, i in await ctx.session.execute(
            select(func.lower(User.email), User.id).where(User.email.is_not(None))
        )
    }
    state = {
        "usernames": taken_usernames,
        "emails": taken_emails,
        "unusable": unusable_password_hash(),
        "bcrypt": legacy_bcrypt_supported(),
        # accounts whose password must survive reruns
        "used": {
            int(i)
            for (i,) in await ctx.session.execute(
                select(User.id).where(
                    (User.last_login_at.is_not(None)) | (User.password_changed_at.is_not(None))
                )
            )
        },
    }
    if not state["bcrypt"]:
        ctx.issue(
            "user",
            "staff",
            None,
            "bcrypt_not_supported",
            "Backend hasher cannot verify legacy bcrypt: staff get set-password links",
            "info",
        )
    await _staff_users(ctx, state)
    await ctx.commit()
    await _portal_users(ctx, state)
    await ctx.commit()


def _claim_username(state: dict[str, Any], wanted: str, own_id: int | None) -> str:
    base = re.sub(r"\s+", "", wanted)[:90] or "user"
    candidate, n = base, 2
    while state["usernames"].get(candidate.lower()) not in (None, own_id):
        candidate = f"{base}-{n}"
        n += 1
    state["usernames"][candidate.lower()] = own_id if own_id is not None else -1
    return candidate


def _claim_email(state: dict[str, Any], email: str | None, own_id: int | None) -> str | None:
    if not email or "@" not in email:
        return None
    holder = state["emails"].get(email.lower())
    if holder not in (None, own_id):
        return None
    state["emails"][email.lower()] = own_id if own_id is not None else -1
    return email


async def _staff_users(ctx: Context, state: dict[str, Any]) -> None:
    from app.modules.users.models import User

    roles: dict[int, int] = {}
    for r in ctx.legacy.all("staff_roles"):
        sid = cv.int_or_none(r.get("staff_id"))
        if sid is not None and sid not in roles and r.get("role_id") is not None:
            roles[sid] = int(r["role_id"])
    mapping = await ctx.idmap.load("user_staff")
    items = []
    for row in ctx.legacy.all("staff", ["id", "employee_id", "email", "password", "is_active"]):
        sid = int(row["id"])
        staff_id = await ctx.idmap.get("staff", sid)
        if staff_id is None:
            ctx.skip("user_staff", "staff", sid, "missing_parent", "Staff record not migrated")
            continue
        own = mapping.get(str(sid))
        password = cv.text(row.get("password")) or ""
        email = cv.text(row.get("email"), 255)
        if not password and not email:
            ctx.issue("user_staff", "staff", sid, "no_login", "Staff had no login", "info")
            continue
        claimed_email = _claim_email(state, email, own)
        if email and claimed_email is None:
            ctx.warn(
                "user_staff",
                "staff",
                sid,
                "email_in_use",
                "Email already used by another account; login email left empty",
            )
        keep_hash = state["bcrypt"] and bool(_BCRYPT.match(password))
        role_id = await ctx.idmap.get("role", roles.get(sid))
        if role_id is None:
            ctx.warn(
                "user_staff", "staff_roles", sid, "no_role", "No role mapped; login has no role"
            )
        items.append(
            (
                sid,
                {
                    "username": _claim_username(
                        state, cv.text(row.get("employee_id"), 90) or f"staff{sid}", own
                    ),
                    "email": claimed_email,
                    "password_hash": password if keep_hash else state["unusable"],
                    "must_change_password": not keep_hash,
                    "user_type": "staff",
                    "role_id": role_id,
                    "staff_id": staff_id,
                    "student_id": None,
                    "guardian_id": None,
                    "is_active": bool(cv.int_or_none(row.get("is_active"))),
                },
            )
        )
    await ctx.upsert("user_staff", User, _keep_used_passwords(items, mapping, state["used"]))


async def _portal_users(ctx: Context, state: dict[str, Any]) -> None:
    from app.modules.core_students.models import Guardian, Student
    from app.modules.users.models import User

    mapping = await ctx.idmap.load("user")
    guardian_used: set[int] = {
        int(g)
        for (g,) in await ctx.session.execute(
            select(User.guardian_id).where(User.guardian_id.is_not(None))
        )
    }
    student_emails = await pairs(ctx, select(Student.id, Student.email))
    guardian_emails = await pairs(ctx, select(Guardian.id, Guardian.guardian_email))
    student_used: set[int] = {
        int(s)
        for (s,) in await ctx.session.execute(
            select(User.student_id).where(User.student_id.is_not(None))
        )
    }
    # The password column is deliberately not selected.
    columns = ["id", "user_id", "username", "childs", "role", "is_active"]
    items = []
    for batch in ctx.legacy.batches("users", ctx.batch_size, columns):
        for row in batch:
            uid = int(row["id"])
            role = (cv.text(row.get("role")) or "").lower()
            own = mapping.get(str(uid))
            values: dict[str, Any] = {
                "password_hash": state["unusable"],
                "must_change_password": True,
                "role_id": None,
                "staff_id": None,
                "is_active": cv.yes(row.get("is_active") or "yes"),
            }
            if role == "student":
                student_id = await ctx.idmap.get("student", row.get("user_id"))
                if student_id is None:
                    ctx.skip("user", "users", uid, "missing_parent", "Student not migrated")
                    continue
                if student_id in student_used and own is None:
                    ctx.skip(
                        "user", "users", uid, "student_has_login", "The student already has a login"
                    )
                    continue
                student_used.add(student_id)
                email = student_emails.get(student_id)
                values.update(user_type="student", student_id=student_id, guardian_id=None)
            elif role == "parent":
                guardian_id = await ctx.idmap.get("guardian", f"p{uid}")
                if guardian_id is None:
                    for child in (cv.text(row.get("childs")) or "").split(","):
                        child_id = await ctx.idmap.get("student", child.strip() or None)
                        if child_id is not None:
                            guardian_id = await _guardian_of(ctx, child_id)
                            break
                if guardian_id is None:
                    ctx.skip("user", "users", uid, "orphan_parent", "Parent login has no children")
                    continue
                if guardian_id in guardian_used and own is None:
                    ctx.skip(
                        "user",
                        "users",
                        uid,
                        "family_has_login",
                        "The family already has a parent login",
                    )
                    continue
                guardian_used.add(guardian_id)
                email = guardian_emails.get(guardian_id)
                values.update(user_type="parent", guardian_id=guardian_id, student_id=None)
            else:
                ctx.skip("user", "users", uid, "unknown_role", f"Unsupported legacy role '{role}'")
                continue
            values["username"] = _claim_username(
                state, cv.text(row.get("username"), 90) or f"{role}{uid}", own
            )
            values["email"] = _claim_email(state, email, own)
            items.append((uid, values))
        ctx.say(f"portal users: {len(items)}")
    await ctx.upsert("user", User, _keep_used_passwords(items, mapping, state["used"]))


def _keep_used_passwords(
    items: list[tuple[Any, dict[str, Any]]], mapping: dict[str, int], used: set[int]
) -> list[tuple[Any, dict[str, Any]]]:
    out = []
    for legacy_id, values in items:
        if mapping.get(str(legacy_id)) in used:
            values = {
                k: v
                for k, v in values.items()
                if k not in {"password_hash", "must_change_password"}
            }
        out.append((legacy_id, values))
    return out


async def _guardian_of(ctx: Context, student_id: int) -> int | None:
    from app.modules.core_students.models import StudentGuardian

    return await ctx.session.scalar(
        select(StudentGuardian.guardian_id).where(
            StudentGuardian.student_id == student_id, StudentGuardian.is_primary.is_(True)
        )
    )
