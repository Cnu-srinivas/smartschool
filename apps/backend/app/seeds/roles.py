"""System roles and their default permission sets (applied only when a role is created)."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import CATALOG, all_permission_keys, get_resource
from app.modules.roles.models import Permission, Role, RolePermission

SUPER_ADMIN = "Super Admin"


def _all_of(*resources: str) -> set[str]:
    keys: set[str] = set()
    for key in resources:
        resource = get_resource(key)
        if resource is None:
            raise RuntimeError(f"Unknown resource in role defaults: {key}")
        keys.update(resource.permission_keys())
    return keys


def _view(*resources: str) -> set[str]:
    return {f"{r}:view" for r in resources}


def _module(*modules: str) -> set[str]:
    return {
        k for m in CATALOG if m.key in modules for r in m.resources for k in r.permission_keys()
    }


COMMON_STAFF = _all_of("calendar_todo", "staff_leave_request") | _view(
    "notice_board", "student", "class", "section", "chat"
)

ADMIN = all_permission_keys() - _all_of("role", "module_setting", "backup", "restore") | _view(
    "role"
)

TEACHER = (
    COMMON_STAFF
    | _view("subject", "subject_group", "class_timetable", "teacher_timetable", "class_teacher")
    | _all_of("student_attendance", "attendance_by_date", "student_leave", "student_timeline")
    | _view("exam_group", "exam", "exam_subject", "exam_schedule", "exam_student", "exam_result")
    | _all_of("exam_marks", "marks_import", "print_admit_card", "print_marksheet")
    | _module("homework", "lesson_plan")
    | _all_of("online_exam", "question_bank", "question_import", "online_exam_question")
    | _all_of("online_exam_student", "content", "video_tutorial")
    | _view("attendance_report", "exam_marks_report", "syllabus_status_report", "student_report")
)

ACCOUNTANT = (
    COMMON_STAFF
    | _module("fees_collection", "income", "expense")
    | _all_of("staff_payroll")
    | _view(
        "fees_statement", "balance_fees_report", "balance_fees_report_with_remark",
        "balance_fees_statement", "fees_collection_report", "online_fees_collection_report",
        "daily_collection_report", "income_report", "income_group_report", "expense_report",
        "expense_group_report", "payroll_report", "fees_collection_expense_monthly_chart",
        "fees_collection_expense_yearly_chart", "monthly_fees_collection_widget",
        "monthly_expense_widget", "fees_overview_widget", "fees_awaiting_payment_widget",
    )
)  # fmt: skip

LIBRARIAN = (
    COMMON_STAFF
    | _module("library")
    | _view(
        "book_issue_report", "book_due_report", "book_inventory_report",
        "book_issue_return_report", "library_overview_widget", "staff",
    )
)  # fmt: skip

RECEPTIONIST = (
    COMMON_STAFF
    | _module("front_office")
    | _all_of("online_admission")
    | _view("online_admission_report", "enquiry_overview_widget", "converted_leads_widget")
)

SYSTEM_ROLES: dict[str, tuple[str, frozenset[str] | set[str]]] = {
    SUPER_ADMIN: ("Full access to everything (cannot be edited)", set()),
    "Admin": ("School administrator", ADMIN),
    "Teacher": ("Teaching staff", TEACHER),
    "Accountant": ("Fees, income, expense and payroll", ACCOUNTANT),
    "Librarian": ("Library management", LIBRARIAN),
    "Receptionist": ("Front office and admissions", RECEPTIONIST),
}


async def _assign(db: AsyncSession, role: Role, keys: Iterable[str]) -> None:
    wanted = set(keys)
    perms = [p for p in (await db.execute(select(Permission))).scalars() if p.key in wanted]
    db.add_all(RolePermission(role_id=role.id, permission_id=p.id) for p in perms)


async def seed_roles(db: AsyncSession) -> dict[str, int]:
    existing = {r.name: r for r in (await db.execute(select(Role))).scalars()}
    created = 0
    for name, (description, keys) in SYSTEM_ROLES.items():
        role = existing.get(name)
        if role is None:
            role = Role(
                name=name,
                description=description,
                is_system=True,
                is_superadmin=name == SUPER_ADMIN,
            )
            db.add(role)
            await db.flush()
            if not role.is_superadmin:
                await _assign(db, role, keys)
            created += 1
        else:
            role.is_system = True
            role.is_superadmin = name == SUPER_ADMIN
    await db.flush()
    return {"created": created}
