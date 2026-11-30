"""Students, families (siblings), previous-year enrollments, promotion into the current year,
leavers, alumni, repeaters, a multi-class student, a disabled student and portal logins.

Flow (all through the students / multi_class services):
1. every student who was at school last year is admitted into the *previous* year
   (``students.service.admit``: profile + family + enrollment), Class 1 newcomers and a
   late joiner straight into the current year;
2. ``enrollment_service.promote`` moves last year's class-sections up one class (two
   students repeat, four leave); last year's Class 10 become alumni;
3. named demo students get logins with the shared demo password.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.core_staff.models import Gender
from app.modules.core_students.models import (
    BloodGroup,
    Enrollment,
    EnrollmentStatus,
    GuardianRelation,
    StudentGuardian,
)
from app.modules.multi_class import service as multi_class_service
from app.modules.multi_class.schemas import MultiClassEnrollmentCreate
from app.modules.students import enrollment_service
from app.modules.students import service as students_service
from app.modules.students.schemas import (
    DisableReasonCreate,
    DisableRequest,
    EnrollmentUpdate,
    GuardianInput,
    LookupCreate,
    PromotionAction,
    PromotionItem,
    PromotionRequest,
    StudentCreate,
    StudentSettingsUpdate,
)
from app.modules.users import service as users_service
from app.modules.users.models import UserType
from app.seeds.demo.context import DEMO_PASSWORD, DemoContext, DemoUser
from app.seeds.demo.core import plan
from app.seeds.demo.core._common import (
    BOY_NAMES,
    CITY,
    FATHER_NAMES,
    GIRL_NAMES,
    MOTHER_NAMES,
    OCCUPATIONS,
    RELIGIONS,
    STATE,
    SURNAMES,
    address,
    current_year,
    email_for,
    phone,
    previous_year,
    superadmin_actor,
)

CATEGORIES = ["General", "OBC", "SC/ST", "EWS"]
HOUSES = ["Ruby House", "Sapphire House", "Emerald House", "Topaz House"]
DISABLE_REASONS = ["Transfer certificate issued", "Long absence", "Fees default"]
SIBLING_FAMILIES = 17


@dataclass(slots=True)
class Family:
    surname: str
    father: str
    mother: str
    relation: GuardianRelation = GuardianRelation.FATHER
    guardian_other: str | None = None  # e.g. a grandparent
    login: str | None = None
    guardian_id: int | None = None
    children: list[Pupil] = field(default_factory=list)


@dataclass(slots=True)
class Pupil:
    first: str
    gender: Gender
    family: Family
    current: tuple[str, str] | None  # (class, section) this year; None = left / alumni
    previous: tuple[str, str] | None  # last year; None = new this year
    key: str | None = None  # demo login username or ref key
    action: PromotionAction | None = None  # how last year ended (None = alumni / new)
    late_joiner: bool = False
    student_id: int = 0
    prev_enrollment_id: int = 0
    enrollment_id: int = 0
    roll_no: str | None = None
    prev_roll_no: str | None = None

    @property
    def name(self) -> str:
        return f"{self.first} {self.family.surname}"


# Named students: key -> (first, gender, current class-section, family key, purpose).
NAMED: dict[str, tuple[str, Gender, tuple[str, str], str, str]] = {
    "demo.student": ("Aarav", Gender.MALE, ("Class 5", "A"), "gupta",
                     "Regular student in Class 5-A (timetable, attendance, results, fees)"),
    "sibling.of.demo.student": ("Diya", Gender.FEMALE, ("Class 9", "A"), "gupta", ""),
    "parent2.child": ("Kabir", Gender.MALE, ("Class 2", "A"), "saxena", ""),
    "demo.student.fees": ("Rohit", Gender.MALE, ("Class 9", "A"), "yadav",
                          "Has overdue and partially paid fees with a late fine"),
    "demo.student.weak": ("Tanvi", Gender.FEMALE, ("Class 5", "A"), "chauhan",
                          "Fails two subjects in Term 1 and has ~60% attendance"),
    "demo.student.multiclass": ("Ishaan", Gender.MALE, ("Class 9", "B"), "kaul",
                                "Class 9-B student who also attends Class 10-A (multi-class)"),
    "demo.student.transport": ("Meera", Gender.FEMALE, ("Class 5", "B"), "pillay",
                               "Uses school transport and hostel (extended seeders)"),
    "demo.student.disabled": ("Nikhil", Gender.MALE, ("Class 9", "B"), "dsilva",
                              "Disabled student (with a reason): sign-in is refused"),
}  # fmt: skip
NAMED_FAMILIES: dict[str, tuple[str, str, str, str | None]] = {
    # key -> (surname, father, mother, parent login)
    "gupta": ("Gupta", "Rakesh", "Anjali", "demo.parent"),
    "saxena": ("Saxena", "Alok", "Shalini", "demo.parent2"),
    "yadav": ("Yadav", "Sunil", "Rekha", None),
    "chauhan": ("Chauhan", "Mohan", "Geeta", None),
    "kaul": ("Kaul", "Hemant", "Smita", None),
    "pillay": ("Pillay", "Girish", "Deepa", None),
    "dsilva": ("D'Silva", "Naveen", "Preeti", None),
}
PARENT_PURPOSE = {
    "demo.parent": "Parent of two children (Class 5-A and Class 9-A): child switcher",
    "demo.parent2": "Parent of one child (Class 2-A)",
}


def _section_size(cs: tuple[str, str], rng: Any) -> int:
    return 10 + rng.randint(0, 3)


def _prev_cs(cs: tuple[str, str]) -> tuple[str, str] | None:
    n = plan.class_number(cs[0])
    if n == 1:
        return None
    name = f"Class {n - 1}"
    return (name, cs[1] if cs[1] in plan.sections_of(name) else "A")


def _next_cs(cs: tuple[str, str]) -> tuple[str, str] | None:
    n = plan.class_number(cs[0])
    if n == 10:
        return None
    name = f"Class {n + 1}"
    return (name, cs[1] if cs[1] in plan.sections_of(name) else "A")


def build_pupils(rng: Any) -> list[Pupil]:
    """The deterministic list of every student (current, left and alumni)."""
    surnames = list(SURNAMES)
    rng.shuffle(surnames)

    def first_name(gender: Gender) -> str:
        return str(rng.choice(BOY_NAMES if gender is Gender.MALE else GIRL_NAMES))

    def new_family(surname: str | None = None) -> Family:
        s = surname or surnames[rng.randrange(len(surnames))]
        return Family(surname=s, father=rng.choice(FATHER_NAMES), mother=rng.choice(MOTHER_NAMES))

    pupils: list[Pupil] = []
    families = {
        k: Family(surname=s, father=f, mother=m, login=lg)
        for k, (s, f, m, lg) in NAMED_FAMILIES.items()
    }
    seats: list[tuple[str, str]] = []
    for cs in plan.CLASS_SECTIONS:
        seats.extend([cs] * _section_size(cs, rng))
    for key, (first, gender, cs, fam, _) in NAMED.items():
        seats.remove(cs)
        pupil = Pupil(first, gender, families[fam], cs, _prev_cs(cs), key=key)
        families[fam].children.append(pupil)
        pupils.append(pupil)
    rng.shuffle(seats)

    # Sibling families: 2-3 children in different classes.
    for f in range(SIBLING_FAMILIES):
        family = new_family(surnames[f % len(surnames)])
        if f % 6 == 0:
            family.relation = GuardianRelation.MOTHER
        if f == 4:
            family.relation = GuardianRelation.OTHER
            family.guardian_other = f"{rng.choice(FATHER_NAMES)} {family.surname}"
        wanted = 3 if f % 5 == 0 else 2
        classes: set[str] = set()
        for seat in list(seats):
            if seat[0] in classes:
                continue
            seats.remove(seat)
            classes.add(seat[0])
            gender = Gender.MALE if rng.random() < 0.5 else Gender.FEMALE
            pupil = Pupil(first_name(gender), gender, family, seat, _prev_cs(seat))
            family.children.append(pupil)
            pupils.append(pupil)
            if len(classes) == wanted:
                break
    for seat in seats:
        gender = Gender.MALE if rng.random() < 0.5 else Gender.FEMALE
        family = new_family()
        pupil = Pupil(first_name(gender), gender, family, seat, _prev_cs(seat))
        family.children.append(pupil)
        pupils.append(pupil)

    # Repeaters (same class as last year) and a late joiner (no history, joined recently).
    repeaters = [
        p for p in pupils if p.key is None and p.current in (("Class 4", "A"), ("Class 7", "A"))
    ]
    for cs in (("Class 4", "A"), ("Class 7", "A")):
        pupil = next(p for p in repeaters if p.current == cs)
        pupil.previous = cs
        pupil.action = PromotionAction.REPEAT
        pupil.key = f"repeater.{plan.class_number(cs[0])}"
    late = next(p for p in pupils if p.key is None and p.current == ("Class 2", "B"))
    late.previous = None
    late.late_joiner = True
    late.key = "late_joiner"
    for p in pupils:
        if p.previous is not None and p.action is None:
            p.action = PromotionAction.PROMOTE

    # Last year only: Class 10 graduates (alumni) and four students who left.
    for section in ("A", "B"):
        for _ in range(6):
            gender = Gender.MALE if rng.random() < 0.5 else Gender.FEMALE
            family = new_family()
            pupil = Pupil(first_name(gender), gender, family, None, ("Class 10", section))
            pupil.key = "alumni"
            family.children.append(pupil)
            pupils.append(pupil)
    for cs in (("Class 3", "A"), ("Class 6", "A"), ("Class 8", "A"), ("Class 9", "B")):
        gender = Gender.MALE if rng.random() < 0.5 else Gender.FEMALE
        family = new_family()
        pupil = Pupil(
            first_name(gender), gender, family, None, cs, key="left", action=PromotionAction.LEAVE
        )
        family.children.append(pupil)
        pupils.append(pupil)

    # Roll numbers: alphabetical within each class-section and year.
    for attr, roll in (("current", "roll_no"), ("previous", "prev_roll_no")):
        groups: dict[tuple[str, str], list[Pupil]] = defaultdict(list)
        for p in pupils:
            cs = getattr(p, attr)
            if cs is not None:
                groups[cs].append(p)
        for members in groups.values():
            for n, p in enumerate(sorted(members, key=lambda x: (x.first, x.family.surname)), 1):
                setattr(p, roll, str(n))
    return pupils


def _guardian_input(family: Family, rng: Any) -> GuardianInput:
    father = f"{family.father} {family.surname}"
    mother = f"{family.mother} {family.surname}"
    if family.relation is GuardianRelation.MOTHER:
        name, relation = mother, "Mother"
    elif family.relation is GuardianRelation.OTHER:
        name, relation = family.guardian_other or father, "Grandfather"
    else:
        name, relation = father, "Father"
    slug = family.login or f"{name.split()[0]}.{family.surname}.{rng.randint(10, 99)}"
    return GuardianInput(
        father_name=father,
        father_phone=phone(rng),
        father_occupation=rng.choice(OCCUPATIONS),
        mother_name=mother,
        mother_phone=phone(rng),
        mother_occupation=rng.choice(OCCUPATIONS),
        guardian_is=family.relation,
        guardian_name=name,
        guardian_relation=relation,
        guardian_phone=phone(rng),
        guardian_email=email_for("parent", slug),
        guardian_occupation=rng.choice(OCCUPATIONS),
        guardian_address=address(rng),
    )


async def _lookups(db: AsyncSession, ctx: DemoContext, actor: Any) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {"category": [], "house": [], "reason": []}
    for name in CATEGORIES:
        row = await students_service.create_lookup(
            db, actor, "student_category", LookupCreate(name=name)
        )
        out["category"].append(row.id)
    for name in HOUSES:
        row = await students_service.create_lookup(
            db, actor, "student_house", LookupCreate(name=name, description=f"{name} (sports)")
        )
        out["house"].append(row.id)
    for name in DISABLE_REASONS:
        row = await students_service.create_lookup(
            db, actor, "disable_reason", DisableReasonCreate(name=name)
        )
        out["reason"].append(row.id)
    ctx.refs["student_category_ids"] = out["category"]
    ctx.refs["student_house_ids"] = out["house"]
    ctx.refs["disable_reason_ids"] = out["reason"]
    return out


async def seed_students(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await superadmin_actor(db, ctx)
    rng = ctx.rng
    cur = await current_year(db, ctx)
    prev = await previous_year(db, ctx)
    lookups = await _lookups(db, ctx, actor)
    pupils = build_pupils(rng)

    # 1. Admissions (previous year for everyone with history, else the current year).
    seq = 0
    for pupil in pupils:
        seq += 1
        in_prev = pupil.previous is not None
        year = prev if in_prev else cur
        cs = pupil.previous if in_prev else pupil.current
        assert cs is not None  # noqa: S101
        n = plan.class_number(cs[0])
        age = n + 5
        start_year = year.start_date.year
        dob = date(
            start_year - age - (1 if rng.random() < 0.4 else 0),
            rng.randint(1, 12),
            rng.randint(1, 28),
        )
        joined_years_ago = rng.randint(0, max(0, n - 1))
        if pupil.late_joiner:
            admission = ctx.today - timedelta(days=10)
        elif in_prev:
            admission = date(start_year - joined_years_ago, 4, rng.randint(2, 20))
        else:
            admission = cur.start_date + timedelta(days=rng.randint(0, 9))
        family = pupil.family
        guardian = None if family.guardian_id else _guardian_input(family, rng)
        email = None
        if n >= 5 or pupil.key in NAMED:
            email = email_for(pupil.first, family.surname, f"s{seq}")
        data = StudentCreate(
            admission_no=f"GV{admission.year}{seq:04d}",
            admission_date=admission,
            first_name=pupil.first,
            last_name=family.surname,
            gender=pupil.gender,
            date_of_birth=dob,
            class_section_id=ctx.class_section_ids[cs],
            roll_no=pupil.prev_roll_no if in_prev else pupil.roll_no,
            guardian_id=family.guardian_id,
            guardian=guardian,
            blood_group=rng.choice(list(BloodGroup)),
            religion=rng.choice(RELIGIONS),
            category_id=rng.choice(lookups["category"]) if rng.random() < 0.8 else None,
            house_id=rng.choice(lookups["house"]) if n >= 3 else None,
            mobile_no=phone(rng) if n >= 8 else None,
            email=email,
            current_address=address(rng),
            permanent_address=address(rng),
            city=CITY,
            state=STATE,
            postal_code=f"5600{rng.randint(10, 99)}",
            is_rte=rng.random() < 0.05,
            previous_school="Little Steps Pre-School"
            if joined_years_ago == n - 1
            else "Sunrise Public School",
            height_cm=None,
            note="Joined mid-term (transfer from another city)" if pupil.late_joiner else None,
        )
        student, _ = await students_service.admit(db, actor, year, data, None)
        pupil.student_id = student.id
        if family.guardian_id is None:
            family.guardian_id = await db.scalar(
                select(StudentGuardian.guardian_id).where(StudentGuardian.student_id == student.id)
            )
            ctx.guardian_ids.append(family.guardian_id)  # type: ignore[arg-type]
        enrollment_id = await db.scalar(
            select(Enrollment.id).where(
                Enrollment.student_id == student.id, Enrollment.academic_year_id == year.id
            )
        )
        if in_prev:
            pupil.prev_enrollment_id = enrollment_id  # type: ignore[assignment]
        else:
            pupil.enrollment_id = enrollment_id  # type: ignore[assignment]
        if seq % 25 == 0:
            await db.commit()
    await db.commit()

    # 2. Promotion (grouped by source and target class-section).
    batches: dict[tuple[tuple[str, str], tuple[str, str]], list[Pupil]] = defaultdict(list)
    for pupil in pupils:
        if pupil.previous is None or pupil.key == "alumni":
            continue
        target = pupil.current or _next_cs(pupil.previous) or pupil.previous
        batches[(pupil.previous, target)].append(pupil)
    for (src, dst), members in sorted(batches.items()):
        await enrollment_service.promote(
            db,
            actor,
            PromotionRequest(
                from_academic_year_id=prev.id,
                from_class_section_id=ctx.class_section_ids[src],
                to_academic_year_id=cur.id,
                to_class_section_id=ctx.class_section_ids[dst],
                students=[
                    PromotionItem(
                        student_id=p.student_id,
                        action=p.action or PromotionAction.PROMOTE,
                        roll_no=p.roll_no if p.action is not PromotionAction.LEAVE else None,
                    )
                    for p in members
                ],
            ),
        )
    # Last year's Class 10 passed out.
    for pupil in pupils:
        if pupil.key == "alumni":
            await enrollment_service.update_enrollment(
                db,
                actor,
                pupil.prev_enrollment_id,
                EnrollmentUpdate(status=EnrollmentStatus.ALUMNI, left_on=prev.end_date),
            )
            ctx.alumni_student_ids.append(pupil.student_id)
    # The promotion service stamps ``enrolled_on``/``left_on`` with the wall-clock date; the
    # demo is relative to ctx.today, so align them with the year boundaries (data fix-up,
    # no business rule involved: both columns are informational and used by roster filters).
    await db.execute(
        update(Enrollment)
        .where(
            Enrollment.academic_year_id == cur.id,
            Enrollment.student_id.in_([p.student_id for p in pupils if p.previous is not None]),
        )
        .values(enrolled_on=cur.start_date)
    )
    await db.execute(
        update(Enrollment)
        .where(
            Enrollment.academic_year_id == prev.id,
            Enrollment.status == EnrollmentStatus.LEFT,
        )
        .values(left_on=prev.end_date - timedelta(days=20))
    )
    await db.execute(
        update(Enrollment)
        .where(Enrollment.academic_year_id == prev.id, Enrollment.enrolled_on < prev.start_date)
        .values(enrolled_on=prev.start_date)
    )
    await db.commit()
    for pupil in pupils:
        if pupil.current is not None and not pupil.enrollment_id:
            pupil.enrollment_id = await db.scalar(  # type: ignore[assignment]
                select(Enrollment.id).where(
                    Enrollment.student_id == pupil.student_id,
                    Enrollment.academic_year_id == cur.id,
                )
            )

    by_key = {p.key: p for p in pupils if p.key}
    # 3. Multi-class: also attends Class 10-A.
    multi = by_key["demo.student.multiclass"]
    await multi_class_service.add_enrollment(
        db,
        actor,
        cur,
        MultiClassEnrollmentCreate(
            student_id=multi.student_id,
            class_section_id=ctx.class_section_ids[("Class 10", "A")],
            note="Attends Class 10-A Computer Science (advanced track)",
        ),
    )

    # 4. Logins for the named students and parents.
    logins = 0
    for key, (_, _, _, _, purpose) in NAMED.items():
        if not key.startswith("demo."):
            continue
        pupil = by_key[key]
        user = await users_service.create_user(
            db,
            actor,
            username=key,
            password=DEMO_PASSWORD,
            user_type=UserType.STUDENT,
            email=None,
            student_id=pupil.student_id,
        )
        logins += 1
        ctx.users.append(
            DemoUser(
                username=key,
                user_type="student",
                role=None,
                full_name=pupil.name,
                purpose=purpose,
                user_id=user.id,
                student_id=pupil.student_id,
            )
        )
    for fam_key in ("gupta", "saxena"):
        pupil = next(p for p in pupils if p.family.login == NAMED_FAMILIES[fam_key][3])
        family = pupil.family
        assert family.login is not None  # noqa: S101
        assert family.guardian_id is not None  # noqa: S101
        user = await users_service.create_user(
            db,
            actor,
            username=family.login,
            password=DEMO_PASSWORD,
            user_type=UserType.PARENT,
            email=email_for("parent", family.login),
            guardian_id=family.guardian_id,
        )
        logins += 1
        ctx.users.append(
            DemoUser(
                username=family.login,
                user_type="parent",
                role=None,
                full_name=f"{family.father} {family.surname}",
                purpose=PARENT_PURPOSE[family.login],
                user_id=user.id,
                guardian_id=family.guardian_id,
            )
        )
    await db.commit()

    # 5. Disabled student (after the login exists, so the refusal can be demonstrated).
    disabled = by_key["demo.student.disabled"]
    await students_service.disable_student(
        db,
        actor,
        disabled.student_id,
        cur,
        DisableRequest(
            disable_reason_id=lookups["reason"][0],
            note="Family relocated; transfer certificate issued on request",
        ),
    )

    # Automatic admission numbers for new admissions from here on (online admission, UI).
    await students_service.update_settings(
        db,
        actor,
        StudentSettingsUpdate(
            auto_admission_no=True,
            admission_no_prefix=f"GV{ctx.today.year}",
            admission_no_digits=4,
            admission_no_next=seq + 1,
        ),
    )

    # 6. Context for the other seeders.
    current = [p for p in pupils if p.current is not None and p is not disabled]
    for p in sorted(current, key=lambda x: (x.current, int(x.roll_no or 0))):  # type: ignore[arg-type]
        assert p.current is not None  # noqa: S101
        cs_id = ctx.class_section_ids[p.current]
        ctx.students_by_class_section.setdefault(cs_id, []).append((p.student_id, p.enrollment_id))
        ctx.student_ids.append(p.student_id)
    for key, pupil in by_key.items():
        if key in ("alumni", "left"):
            continue
        ref = key.removeprefix("demo.")
        ctx.refs[ref] = pupil.student_id
        if pupil.enrollment_id:
            ctx.refs[f"enrollment.{ref}"] = pupil.enrollment_id
    ctx.refs["student.transport"] = by_key["demo.student.transport"].student_id
    ctx.refs["left_student_ids"] = [p.student_id for p in pupils if p.key == "left"]
    ctx.refs["repeater_student_ids"] = [
        p.student_id for p in pupils if p.action is PromotionAction.REPEAT
    ]
    ctx.refs["sibling_family_guardian_ids"] = sorted(
        {p.family.guardian_id for p in pupils if len(p.family.children) > 1}  # type: ignore[misc]
    )
    ctx.refs["_core.pupils"] = pupils
    return {
        "students": len(pupils),
        "current_students": len(ctx.student_ids),
        "families": len(ctx.guardian_ids),
        "sibling_families": len(ctx.refs["sibling_family_guardian_ids"]),
        "alumni": len(ctx.alumni_student_ids),
        "left": len(ctx.refs["left_student_ids"]),
        "repeaters": len(ctx.refs["repeater_student_ids"]),
        "portal_logins": logins,
        "promotion_batches": len(batches),
    }
