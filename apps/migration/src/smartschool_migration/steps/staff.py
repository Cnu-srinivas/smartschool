"""Step ``staff``: departments, designations, roles (+ permissions of custom roles), staff and
class teachers."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select, text

from smartschool_migration import convert as cv
from smartschool_migration.context import Context
from smartschool_migration.steps.academics import ensure_class_section
from smartschool_migration.steps.common import dedupe, existing_by_lower, lower_key, map_aliases

STEP = "staff"
PLAN = [
    ("department", "departments", "name unique; duplicates merged"),
    ("staff_designation", "designations", "name unique; duplicates merged"),
    ("roles", "roles", "matched by name to the seeded system roles; others created"),
    ("roles_permissions", "role_permissions", "custom roles only, via legacy short_code"),
    ("staff", "staff", "employee_id unique; files (photo, resume...) not migrated"),
    ("class_teacher", "class_teachers", ""),
]


async def run(ctx: Context) -> None:
    from app.modules.core_staff.models import Department, Designation

    await _lookup(ctx, "department", "department", "department_name", Department)
    await _lookup(ctx, "designation", "staff_designation", "designation", Designation)
    await _roles(ctx)
    await _staff(ctx)
    await _class_teachers(ctx)
    await ctx.commit()


async def _lookup(ctx: Context, entity: str, table: str, column: str, model: Any) -> None:
    items = []
    for row in ctx.legacy.all(table):
        name = cv.text(row.get(column), 100)
        if not name:
            ctx.skip(entity, table, row["id"], "missing_name", "Empty name")
            continue
        items.append((row["id"], {"name": name, "is_active": cv.yes(row.get("is_active", "yes"))}))
    unique, aliases = dedupe(ctx, entity, table, items, lower_key("name"), "name")
    existing = await existing_by_lower(ctx, model)
    await ctx.upsert(entity, model, unique, adopt=existing, adopt_key=lower_key("name"))
    await map_aliases(ctx, entity, aliases)


def legacy_code_index() -> dict[str, list[Any]]:
    """Legacy ``permission_category.short_code`` -> catalog resources (kept in ``legacy``)."""
    from app.core.permissions import iter_resources

    index: dict[str, list[Any]] = defaultdict(list)
    for _, resource in iter_resources():
        index[resource.legacy or resource.key].append(resource)
    return index


async def _roles(ctx: Context) -> None:
    from app.modules.roles.models import Permission, Role

    existing = {
        name.lower(): (int(i), bool(sa))
        for name, i, sa in await ctx.session.execute(select(Role.name, Role.id, Role.is_superadmin))
    }
    if not existing:
        ctx.skip(
            "role", "roles", None, "target_not_seeded", "No roles: run `migrate prepare-target`"
        )
    categories = {int(r["id"]): r for r in ctx.legacy.all("permission_category")}
    grants: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in ctx.legacy.all("roles_permissions"):
        grants[int(row["role_id"] or 0)].append(row)
    perm_ids = {
        f"{r}:{a}": int(i)
        for r, a, i in await ctx.session.execute(
            select(Permission.resource, Permission.action, Permission.id)
        )
    }
    index = legacy_code_index()

    for row in ctx.legacy.all("roles"):
        name = cv.text(row.get("name"), 100)
        if not name:
            ctx.skip("role", "roles", row["id"], "missing_name", "Empty role name")
            continue
        found = existing.get(name.lower())
        if found is not None:
            await ctx.idmap.put("role", row["id"], found[0])
            ctx.count("role", "matched")
            continue
        role = Role(
            name=name,
            description="Migrated from the legacy system",
            is_system=False,
            is_superadmin=bool(cv.int_or_none(row.get("is_superadmin"))),
            is_active=True,
        )
        ctx.session.add(role)
        await ctx.session.flush()
        existing[name.lower()] = (role.id, role.is_superadmin)
        await ctx.idmap.put("role", row["id"], role.id)
        ctx.count("role", "inserted")

    # Permissions: only for roles created from legacy custom roles (system roles keep the
    # rewrite's reviewed defaults). Grants are added, never removed, so reruns are safe.
    custom_roles = [
        r
        for r in ctx.legacy.all("roles")
        if cv.text(r.get("name"))
        and not cv.int_or_none(r.get("is_system"))
        and not cv.int_or_none(r.get("is_superadmin"))
    ]
    for row in custom_roles:
        role_id = await ctx.idmap.get("role", row["id"])
        if role_id is None:
            continue
        keys: set[str] = set()
        unknown: set[str] = set()
        for grant in grants.get(int(row["id"]), []):
            cat = categories.get(int(grant.get("perm_cat_id") or 0))
            code = cv.text(cat.get("short_code")) if cat else None
            if not code:
                continue
            resources = index.get(code)
            if not resources:
                unknown.add(code)
                continue
            for resource in resources:
                for action in ("view", "add", "edit", "delete"):
                    if cv.int_or_none(grant.get(f"can_{action}")) and any(
                        a.value == action for a in resource.actions
                    ):
                        keys.add(f"{resource.key}:{action}")
        for code in sorted(unknown):
            ctx.warn(
                "role_permission",
                "roles_permissions",
                f"{row['id']}:{code}",
                "unknown_code",
                f"Legacy permission '{code}' has no equivalent",
            )
        ids = [perm_ids[k] for k in sorted(keys) if k in perm_ids]
        if ids:
            await ctx.session.execute(
                text(
                    "INSERT INTO role_permissions (role_id, permission_id)"
                    " SELECT :r, unnest(CAST(:p AS bigint[]))"
                    " ON CONFLICT (role_id, permission_id) DO NOTHING"
                ),
                {"r": role_id, "p": ids},
            )
            ctx.count("role_permission", "granted", len(ids))


async def _staff(ctx: Context) -> None:
    from app.modules.core_staff.models import Staff

    existing_emp = {
        e: int(i) for e, i in await ctx.session.execute(select(Staff.employee_id, Staff.id))
    }
    live_emails = {
        e: int(i)
        for e, i in await ctx.session.execute(
            select(func.lower(Staff.email), Staff.id).where(
                Staff.email.is_not(None), Staff.deleted_at.is_(None)
            )
        )
    }
    mapping = await ctx.idmap.load("staff")
    items = []
    seen_emp: set[str] = set()
    for row in ctx.legacy.all("staff"):
        sid = row["id"]
        emp = cv.text(row.get("employee_id"), 50)
        if not emp or emp in seen_emp:
            ctx.warn(
                "staff",
                "staff",
                sid,
                "employee_id_generated",
                "Missing or duplicate employee_id; generated one",
            )
            emp = f"LEGACY-{sid}"
        seen_emp.add(emp)
        first = cv.text(row.get("name"), 100)
        if not first:
            ctx.warn("staff", "staff", sid, "missing_name", "Empty first name; set to 'Unknown'")
            first = "Unknown"
        email = cv.text(row.get("email"), 255)
        own_id = mapping.get(str(sid)) or existing_emp.get(emp)
        if email:
            holder = live_emails.get(email.lower())
            if holder is not None and holder != own_id:
                ctx.warn(
                    "staff",
                    "staff",
                    sid,
                    "duplicate_email",
                    "Email already used by another staff record; left empty",
                )
                email = None
            else:
                live_emails[email.lower()] = own_id or -int(sid)
        social = {
            k: v
            for k in ("facebook", "twitter", "linkedin", "instagram")
            if (v := cv.text(row.get(k), 255))
        }
        values = {
            "employee_id": emp,
            "first_name": first,
            "last_name": cv.text(row.get("surname"), 100),
            "father_name": cv.text(row.get("father_name"), 150),
            "mother_name": cv.text(row.get("mother_name"), 150),
            "gender": cv.gender(row.get("gender")),
            "date_of_birth": cv.to_date(row.get("dob")),
            "marital_status": cv.marital_status(row.get("marital_status")),
            "email": email,
            "phone": cv.text(row.get("contact_no"), 30),
            "emergency_phone": cv.text(row.get("emergency_contact_no"), 30),
            "current_address": cv.text(row.get("local_address")),
            "permanent_address": cv.text(row.get("permanent_address")),
            "department_id": await ctx.idmap.get("department", row.get("department")),
            "designation_id": await ctx.idmap.get("designation", row.get("designation")),
            "qualification": cv.text(row.get("qualification")),
            "work_experience": cv.text(row.get("work_exp")),
            "date_of_joining": cv.to_date(row.get("date_of_joining")),
            "date_of_leaving": cv.to_date(row.get("date_of_leaving")),
            "contract_type": cv.contract_type(row.get("contract_type")),
            "work_shift": cv.text(row.get("shift"), 50),
            "work_location": cv.text(row.get("location"), 100),
            "basic_salary": cv.money(row.get("basic_salary")),
            "epf_no": cv.text(row.get("epf_no"), 50),
            "bank_account_name": cv.text(row.get("account_title"), 150),
            "bank_account_no": cv.text(row.get("bank_account_no"), 50),
            "bank_name": cv.text(row.get("bank_name"), 150),
            "bank_branch": cv.text(row.get("bank_branch"), 150),
            "bank_ifsc": cv.text(row.get("ifsc_code"), 20),
            "social_links": social,
            "note": cv.text(row.get("note")),
            "is_active": bool(cv.int_or_none(row.get("is_active"))),
            "custom_fields": {},
        }
        if any(
            cv.text(row.get(f))
            for f in (
                "image",
                "resume",
                "joining_letter",
                "resignation_letter",
                "other_document_file",
            )
        ):
            ctx.issue(
                "staff",
                "staff",
                sid,
                "files_not_migrated",
                "Photo/documents are files; copy them with the file import (not in scope)",
                "info",
            )
        items.append((sid, values))
    await ctx.upsert(
        "staff",
        Staff,
        items,
        adopt={k.lower(): v for k, v in existing_emp.items()},
        adopt_key=lambda v: v["employee_id"].lower(),
    )


async def _class_teachers(ctx: Context) -> None:
    from app.modules.academics.models import ClassTeacher

    have = {
        f"{y}:{c}:{s}": int(i)
        for y, c, s, i in await ctx.session.execute(
            select(
                ClassTeacher.academic_year_id,
                ClassTeacher.class_section_id,
                ClassTeacher.staff_id,
                ClassTeacher.id,
            )
        )
    }
    items = []
    seen: set[str] = set()
    for row in ctx.legacy.all("class_teacher"):
        year = await ctx.idmap.get("academic_year", row.get("session_id"))
        cs = await ensure_class_section(ctx, row.get("class_id"), row.get("section_id"))
        staff = await ctx.idmap.get("staff", row.get("staff_id"))
        if year is None or cs is None or staff is None:
            ctx.skip(
                "class_teacher",
                "class_teacher",
                row["id"],
                "missing_parent",
                "Session, class-section or staff not migrated",
            )
            continue
        key = f"{year}:{cs}:{staff}"
        if key in seen:
            continue
        seen.add(key)
        items.append(
            (row["id"], {"academic_year_id": year, "class_section_id": cs, "staff_id": staff})
        )
    await ctx.upsert(
        "class_teacher",
        ClassTeacher,
        items,
        adopt=have,
        adopt_key=lambda v: f"{v['academic_year_id']}:{v['class_section_id']}:{v['staff_id']}",
    )
