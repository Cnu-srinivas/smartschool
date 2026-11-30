"""Departments, designations, the "Exam Coordinator" role, staff records and staff logins."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import CATALOG
from app.modules.core_staff.models import ContractType, Department, Designation, Gender
from app.modules.core_staff.models import MaritalStatus as Marital
from app.modules.hr import staff_service
from app.modules.hr.schemas import MasterCreate, StaffAccountCreate, StaffCreate, StaffDisable
from app.modules.roles import service as roles_service
from app.modules.roles.models import Role
from app.modules.roles.schemas import RoleCreate
from app.modules.users.models import User
from app.seeds.demo.context import DEMO_PASSWORD, DemoContext, DemoUser
from app.seeds.demo.core._common import address, email_for, phone, superadmin_actor

DEPARTMENTS = ["Academics", "Administration", "Accounts", "Library", "Transport", "Support"]
DESIGNATIONS = [
    "Principal", "Administrator", "Senior Teacher", "Teacher", "Accountant", "Librarian",
    "Receptionist", "Exam Coordinator", "Driver", "Lab Assistant", "Office Assistant",
]  # fmt: skip
EXAM_COORDINATOR = "Exam Coordinator"


@dataclass(frozen=True, slots=True)
class StaffSpec:
    key: str  # username for logins ("demo.*"), else an internal key ("t.*", "s.*")
    first: str
    last: str
    gender: Gender
    department: str
    designation: str
    salary: int
    qualification: str
    years: int  # years since joining
    role: str | None = None  # login role (None = no login)
    purpose: str = ""
    teaches: bool = False
    login: bool = False
    must_change: bool = False
    disabled: bool = False
    contract: ContractType = ContractType.PERMANENT


STAFF: list[StaffSpec] = [
    StaffSpec("demo.admin", "Vikram", "Malhotra", Gender.MALE, "Administration",
              "Administrator", 85000, "MBA (Education Management)", 9, "Admin",
              "School administrator: every admin screen except roles/backups", login=True),
    StaffSpec("demo.principal", "Sunita", "Rao", Gender.FEMALE, "Administration", "Principal",
              120000, "M.Ed, PhD (Education)", 14, "Admin",
              "Principal (Admin role): dashboards, approvals, reports", login=True),
    StaffSpec("demo.teacher", "Priya", "Sharma", Gender.FEMALE, "Academics", "Senior Teacher",
              62000, "M.A. English, B.Ed", 8, "Teacher",
              "Class teacher of Class 5-A; teaches English, Social Studies and Art; "
              "marks attendance and exam marks, applied for leave (self-service)",
              teaches=True, login=True),
    StaffSpec("demo.teacher2", "Arjun", "Mehta", Gender.MALE, "Academics", "Teacher", 54000,
              "M.Sc Mathematics, B.Ed", 5, "Teacher",
              "Subject teacher only (Mathematics, Classes 5-8); class teacher of Class 6-A",
              teaches=True, login=True),
    StaffSpec("demo.accountant", "Neha", "Joshi", Gender.FEMALE, "Accounts", "Accountant", 48000,
              "M.Com, CA Inter", 6, "Accountant",
              "Fees collection, offline payment approval, income/expense, payroll",
              login=True),
    StaffSpec("demo.librarian", "Rohan", "Das", Gender.MALE, "Library", "Librarian", 38000,
              "M.Lib.I.Sc", 4, "Librarian", "Library module (books, issue/return)", login=True),
    StaffSpec("demo.receptionist", "Kavita", "Nair", Gender.FEMALE, "Administration",
              "Receptionist", 30000, "B.A., Diploma in Office Management", 3, "Receptionist",
              "Front office and online admission review", login=True),
    StaffSpec("demo.limited", "Sanjay", "Iyer", Gender.MALE, "Academics", EXAM_COORDINATOR,
              52000, "M.Sc Physics, B.Ed", 7, EXAM_COORDINATOR,
              "Custom role 'Exam Coordinator' with only examination permissions (RBAC: "
              "other menus hidden, other APIs 403)", login=True),
    StaffSpec("demo.newhire", "Aisha", "Khan", Gender.FEMALE, "Academics", "Teacher", 42000,
              "B.F.A., B.Ed", 0, "Teacher",
              "New teacher who must change the password at first sign-in", teaches=True,
              login=True, must_change=True, contract=ContractType.PROBATION),
    StaffSpec("demo.disabled", "Manoj", "Pillai", Gender.MALE, "Academics", "Teacher", 45000,
              "M.A. History, B.Ed", 6, "Teacher",
              "Disabled staff member: sign-in is refused (account_disabled)", login=True,
              disabled=True),
    StaffSpec("demo.nisha", "Nisha", "Agarwal", Gender.FEMALE, "Academics", "Senior Teacher",
              64000, "M.Sc Mathematics, B.Ed", 11, "Teacher",
              "Class teacher of Class 9-A (Mathematics 9-10)", teaches=True, login=True),
    StaffSpec("t.ritu", "Ritu", "Verma", Gender.FEMALE, "Academics", "Teacher", 46000,
              "B.A. English, B.Ed", 6, teaches=True),
    StaffSpec("t.deepak", "Deepak", "Choudhary", Gender.MALE, "Academics", "Teacher", 46000,
              "B.Sc, B.Ed", 4, teaches=True),
    StaffSpec("t.farhan", "Farhan", "Qureshi", Gender.MALE, "Academics", "Teacher", 50000,
              "M.Sc Botany, B.Ed", 7, teaches=True),
    StaffSpec("t.lakshmi", "Lakshmi", "Menon", Gender.FEMALE, "Academics", "Teacher", 47000,
              "M.A. Hindi, B.Ed", 10, teaches=True),
    StaffSpec("t.gopal", "Gopal", "Tiwari", Gender.MALE, "Academics", "Senior Teacher", 58000,
              "M.A. Hindi, M.Ed", 15, teaches=True),
    StaffSpec("t.thomas", "Thomas", "Mathew", Gender.MALE, "Academics", "Senior Teacher",
              60000, "M.A. English Literature, B.Ed", 12, teaches=True),
    StaffSpec("t.rahul", "Rahul", "Banerjee", Gender.MALE, "Academics", "Teacher", 55000,
              "M.Sc Physics, B.Ed", 5, teaches=True),
    StaffSpec("t.swati", "Swati", "Kulkarni", Gender.FEMALE, "Academics", "Teacher", 55000,
              "M.Sc Chemistry, B.Ed", 3, teaches=True),
    StaffSpec("t.imran", "Imran", "Sheikh", Gender.MALE, "Academics", "Teacher", 53000,
              "M.Sc Zoology, B.Ed", 2, teaches=True, contract=ContractType.CONTRACT),
    StaffSpec("t.pooja", "Pooja", "Reddy", Gender.FEMALE, "Academics", "Teacher", 51000,
              "M.A. Geography, B.Ed", 6, teaches=True),
    StaffSpec("t.kiran", "Kiran", "Bhatt", Gender.MALE, "Academics", "Teacher", 52000,
              "MCA, B.Ed", 4, teaches=True),
    StaffSpec("t.harpreet", "Harpreet", "Singh", Gender.MALE, "Academics", "Teacher", 44000,
              "B.P.Ed", 8, teaches=True),
    StaffSpec("s.raju", "Raju", "Gowda", Gender.MALE, "Transport", "Driver", 22000,
              "Heavy vehicle licence", 9),
    StaffSpec("s.venkat", "Venkat", "Rao", Gender.MALE, "Transport", "Driver", 21000,
              "Heavy vehicle licence", 3, contract=ContractType.CONTRACT),
    StaffSpec("s.fatima", "Fatima", "Begum", Gender.FEMALE, "Support", "Lab Assistant", 24000,
              "B.Sc Chemistry", 5),
    StaffSpec("s.shankar", "Shankar", "Patil", Gender.MALE, "Support", "Office Assistant",
              18000, "SSLC", 12),
]  # fmt: skip


def _exam_permissions() -> list[str]:
    keys = {
        k
        for m in CATALOG
        if m.key == "examination"
        for r in m.resources
        for k in r.permission_keys()
    }
    keys.add("exam_marks_report:view")
    return sorted(keys)


async def seed_staff(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await superadmin_actor(db, ctx)
    for name in DEPARTMENTS:
        row = await staff_service.create_master(db, actor, Department, MasterCreate(name=name))
        ctx.department_ids[name] = row.id
    for name in DESIGNATIONS:
        row = await staff_service.create_master(db, actor, Designation, MasterCreate(name=name))
        ctx.designation_ids[name] = row.id
    await roles_service.create_role(
        db,
        actor,
        RoleCreate(
            name=EXAM_COORDINATOR,
            description="Demo custom role: examinations only",
            permissions=_exam_permissions(),
        ),
    )
    roles = {r.name: r.id for r in (await db.execute(select(Role))).scalars()}

    rng = ctx.rng
    staff_keys: dict[str, int] = {}
    accounts = 0
    for n, spec in enumerate(STAFF, start=1):
        joined = ctx.today - timedelta(days=spec.years * 365 + rng.randint(10, 200))
        if spec.years == 0:
            joined = ctx.today - timedelta(days=5)
        dob = date(ctx.today.year - rng.randint(26, 55), rng.randint(1, 12), rng.randint(1, 28))
        email = email_for(spec.first, spec.last)
        married = rng.random() < 0.7
        read = await staff_service.create_staff(
            db,
            actor,
            StaffCreate(
                employee_id=f"GV{n:04d}",
                first_name=spec.first,
                last_name=spec.last,
                father_name=f"{rng.choice(['Ramesh', 'Suresh', 'Mahesh', 'Dinesh'])} {spec.last}",
                gender=spec.gender,
                date_of_birth=dob,
                marital_status=Marital.MARRIED if married else Marital.SINGLE,
                email=email,
                phone=phone(rng),
                emergency_phone=phone(rng),
                current_address=address(rng),
                permanent_address=address(rng),
                department_id=ctx.department_ids[spec.department],
                designation_id=ctx.designation_ids[spec.designation],
                qualification=spec.qualification,
                work_experience=f"{spec.years + rng.randint(0, 6)} years",
                date_of_joining=joined,
                contract_type=spec.contract,
                work_shift="Morning",
                work_location="Main campus",
                basic_salary=Decimal(spec.salary),
                epf_no=f"KN/GFD/{100000 + n}",
                bank_account_name=f"{spec.first} {spec.last}",
                bank_account_no=f"{rng.randint(10**11, 10**12 - 1)}",
                bank_name="Greenfield Co-operative Bank",
                bank_branch="Lake View Road",
                bank_ifsc=f"GFCB000{rng.randint(1000, 9999)}",
                social_links={},
                custom_fields={},
            ),
        )
        staff_keys[spec.key] = read.id
        if spec.teaches and not spec.disabled:
            ctx.teacher_ids.append(read.id)
            ctx.staff_ids_by_role.setdefault("Teacher", []).append(read.id)
        elif spec.role and not spec.disabled:
            ctx.staff_ids_by_role.setdefault(spec.role, []).append(read.id)
        if not spec.login:
            continue
        assert spec.role is not None  # noqa: S101
        await staff_service.create_account(
            db,
            actor,
            read.id,
            StaffAccountCreate(
                username=spec.key,
                password=DEMO_PASSWORD,
                role_id=roles[spec.role],
                must_change_password=spec.must_change,
            ),
        )
        accounts += 1
        user = await db.scalar(select(User).where(User.staff_id == read.id))
        assert user is not None  # noqa: S101
        if spec.disabled:
            await staff_service.disable_staff(
                db,
                actor,
                read.id,
                StaffDisable(reason="Resigned; account kept for records", effective_date=ctx.today),
            )
        ctx.users.append(
            DemoUser(
                username=spec.key,
                user_type="staff",
                role=spec.role,
                full_name=f"{spec.first} {spec.last}",
                purpose=spec.purpose,
                user_id=user.id,
                staff_id=read.id,
            )
        )
    ctx.refs["staff_keys"] = staff_keys
    return {
        "departments": len(DEPARTMENTS),
        "designations": len(DESIGNATIONS),
        "custom_roles": 1,
        "staff": len(STAFF),
        "staff_logins": accounts,
    }
