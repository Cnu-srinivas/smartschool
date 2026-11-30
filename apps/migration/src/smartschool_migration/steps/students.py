"""Step ``students``: categories, houses, disable reasons, students, families (guardians),
student-guardian links and enrollments.

Families: legacy siblings share ``students.parent_id`` (the parent login's ``users.id``).
Every group of students with the same non-zero ``parent_id`` becomes one ``guardians`` row;
its father/mother/guardian details come from the group's lowest student id. A student with
no parent login gets a family of their own.

Enrollments: one per ``student_session`` row. The rewrite allows one enrollment per student
per year, so multi-class rows (same student and session) are merged into the row flagged
``default_login`` (or the lowest id); the merged legacy ids map to the kept enrollment so
their attendance, marks and fees still land on it.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, time
from typing import Any

from sqlalchemy import bindparam, select

from smartschool_migration import convert as cv
from smartschool_migration.context import Context
from smartschool_migration.steps.academics import ensure_class_section
from smartschool_migration.steps.common import (
    custom_field_values,
    dedupe,
    existing_by_lower,
    lower_key,
    map_aliases,
)

STEP = "students"
PLAN = [
    ("categories", "student_categories", "name unique; duplicates merged"),
    ("school_houses", "student_houses", "name unique; duplicates merged"),
    ("disable_reason", "disable_reasons", "name unique; duplicates merged"),
    ("students", "students", "profile; photo/documents are files (not migrated)"),
    ("students (parent fields)", "guardians + student_guardians", "siblings share a family"),
    ("student_session", "enrollments", "one per student/year; roll_no from students.roll_no"),
    ("custom_field_values", "students.custom_fields", "belong_to = students"),
]

STUDENT_COLUMNS = [
    "id",
    "parent_id",
    "admission_no",
    "roll_no",
    "admission_date",
    "firstname",
    "middlename",
    "lastname",
    "rte",
    "image",
    "mobileno",
    "email",
    "state",
    "city",
    "pincode",
    "religion",
    "cast",
    "dob",
    "gender",
    "current_address",
    "permanent_address",
    "category_id",
    "school_house_id",
    "blood_group",
    "adhar_no",
    "samagra_id",
    "bank_account_no",
    "bank_name",
    "ifsc_code",
    "guardian_is",
    "father_name",
    "father_phone",
    "father_occupation",
    "mother_name",
    "mother_phone",
    "mother_occupation",
    "guardian_name",
    "guardian_relation",
    "guardian_phone",
    "guardian_occupation",
    "guardian_address",
    "guardian_email",
    "father_pic",
    "mother_pic",
    "guardian_pic",
    "is_active",
    "previous_school",
    "height",
    "weight",
    "measurement_date",
    "dis_reason",
    "note",
    "dis_note",
    "disable_at",
]


async def run(ctx: Context) -> None:
    from app.modules.students.models import DisableReason, StudentCategory, StudentHouse

    await _lookup(ctx, "category", "categories", "category", StudentCategory, 100)
    await _lookup(ctx, "house", "school_houses", "house_name", StudentHouse, 100, "description")
    await _lookup(ctx, "disable_reason", "disable_reason", "reason", DisableReason, 150)
    await ctx.commit()

    state = await _prepare(ctx)
    total = 0
    for batch in ctx.legacy.batches("students", ctx.batch_size, STUDENT_COLUMNS):
        await _students(ctx, batch, state)
        await _enrollments(ctx, [int(r["id"]) for r in batch], state)
        await ctx.commit()
        total += len(batch)
        ctx.say(f"students: {total}")
    if state["photos"]:
        ctx.issue(
            "student",
            "students",
            None,
            "files_not_migrated",
            f"{state['photos']} student/parent photos are files and were not copied",
            "info",
        )


async def _lookup(
    ctx: Context,
    entity: str,
    table: str,
    column: str,
    model: Any,
    max_len: int,
    description: str | None = None,
) -> None:
    items = []
    for row in ctx.legacy.all(table):
        name = cv.text(row.get(column), max_len)
        if not name:
            ctx.skip(entity, table, row["id"], "missing_name", "Empty name")
            continue
        values: dict[str, Any] = {"name": name}
        if "is_active" in row:
            values["is_active"] = cv.yes(row.get("is_active") or "yes")
        if description:
            values["description"] = cv.text(row.get(description))
        items.append((row["id"], values))
    unique, aliases = dedupe(ctx, entity, table, items, lower_key("name"), "name")
    existing = await existing_by_lower(ctx, model)
    await ctx.upsert(entity, model, unique, adopt=existing, adopt_key=lower_key("name"))
    await map_aliases(ctx, entity, aliases)


async def _prepare(ctx: Context) -> dict[str, Any]:
    from app.modules.academic_years.models import AcademicYear
    from app.modules.core_students.models import Enrollment, Student

    # Canonical admission numbers: the lowest legacy id keeps a duplicated number.
    adm_owner: dict[str, int] = {}
    for r in ctx.legacy.query("SELECT id, admission_no FROM students ORDER BY id"):
        adm = cv.text(r.get("admission_no"), 50)
        if adm and adm not in adm_owner:
            adm_owner[adm] = int(r["id"])
    first_child = {
        int(r["parent_id"]): int(r["first_id"])
        for r in ctx.legacy.query(
            "SELECT parent_id, MIN(id) AS first_id FROM students"
            " WHERE parent_id > 0 GROUP BY parent_id"
        )
    }
    years = {
        int(i): start
        for i, start in await ctx.session.execute(select(AcademicYear.id, AcademicYear.start_date))
    }
    rolls: dict[tuple[int, int, str], int] = {
        (int(y), int(c), str(r)): int(i)
        for y, c, r, i in await ctx.session.execute(
            select(
                Enrollment.academic_year_id,
                Enrollment.class_section_id,
                Enrollment.roll_no,
                Enrollment.id,
            ).where(Enrollment.roll_no.is_not(None))
        )
    }
    target_adm = {
        a: int(i) for a, i in await ctx.session.execute(select(Student.admission_no, Student.id))
    }
    return {
        "adm_owner": adm_owner,
        "first_child": first_child,
        "years": years,
        "rolls": rolls,
        "target_adm": target_adm,
        "roll_of": {},
        "photos": 0,
    }


def _family_key(row: dict[str, Any]) -> str:
    parent = cv.int_or_none(row.get("parent_id")) or 0
    return f"p{parent}" if parent > 0 else f"s{row['id']}"


def _guardian_values(row: dict[str, Any]) -> dict[str, Any]:
    relation = (cv.text(row.get("guardian_is")) or "").lower()
    if relation not in {"father", "mother", "other"}:
        relation = "other" if cv.text(row.get("guardian_name")) else "father"
    return {
        "father_name": cv.text(row.get("father_name"), 150),
        "father_phone": cv.text(row.get("father_phone"), 30),
        "father_occupation": cv.text(row.get("father_occupation"), 150),
        "mother_name": cv.text(row.get("mother_name"), 150),
        "mother_phone": cv.text(row.get("mother_phone"), 30),
        "mother_occupation": cv.text(row.get("mother_occupation"), 150),
        "guardian_is": relation,
        "guardian_name": cv.text(row.get("guardian_name"), 150),
        "guardian_relation": cv.text(row.get("guardian_relation"), 50),
        "guardian_phone": cv.text(row.get("guardian_phone"), 30),
        "guardian_email": cv.text(row.get("guardian_email"), 255),
        "guardian_occupation": cv.text(row.get("guardian_occupation"), 150),
        "guardian_address": cv.text(row.get("guardian_address")),
    }


async def _students(ctx: Context, batch: list[dict[str, Any]], state: dict[str, Any]) -> None:
    from app.modules.core_students.models import Guardian, Student, StudentGuardian

    custom = custom_field_values(ctx, "students", [int(r["id"]) for r in batch])
    student_items = []
    family_rows: dict[str, dict[str, Any]] = {}
    for row in batch:
        sid = int(row["id"])
        adm = cv.text(row.get("admission_no"), 50)
        if not adm or state["adm_owner"].get(adm) != sid:
            ctx.warn(
                "student",
                "students",
                sid,
                "admission_no_generated",
                "Missing or duplicate admission number; generated LEGACY-<id>",
            )
            adm = f"LEGACY-{sid}"
        first = cv.text(row.get("firstname"), 100)
        if not first:
            ctx.warn("student", "students", sid, "missing_name", "Empty first name; set 'Unknown'")
            first = "Unknown"
        if cv.text(row.get("blood_group")) and not cv.blood_group(row.get("blood_group")):
            ctx.warn("student", "students", sid, "blood_group_dropped", "Unrecognised blood group")
        active = cv.yes(row.get("is_active") or "yes")
        disabled_on = cv.to_date(row.get("disable_at"))
        values = {
            "admission_no": adm,
            "admission_date": cv.to_date(row.get("admission_date")),
            "first_name": first,
            "middle_name": cv.text(row.get("middlename"), 100),
            "last_name": cv.text(row.get("lastname"), 100),
            "gender": cv.gender(row.get("gender")),
            "date_of_birth": cv.to_date(row.get("dob")),
            "blood_group": cv.blood_group(row.get("blood_group")),
            "religion": cv.text(row.get("religion"), 50),
            "caste": cv.text(row.get("cast"), 50),
            "category_id": await ctx.idmap.get("category", cv.int_or_none(row.get("category_id"))),
            "house_id": await ctx.idmap.get("house", cv.int_or_none(row.get("school_house_id"))),
            "mobile_no": cv.text(row.get("mobileno"), 30),
            "email": cv.text(row.get("email"), 255),
            "current_address": cv.text(row.get("current_address")),
            "permanent_address": cv.text(row.get("permanent_address")),
            "city": cv.text(row.get("city"), 100),
            "state": cv.text(row.get("state"), 100),
            "postal_code": cv.text(row.get("pincode"), 20),
            "national_id_no": cv.text(row.get("adhar_no"), 50),
            "local_id_no": cv.text(row.get("samagra_id"), 50),
            "is_rte": cv.yes(row.get("rte")),
            "previous_school": cv.text(row.get("previous_school")),
            "height_cm": cv.measurement(row.get("height")),
            "weight_kg": cv.measurement(row.get("weight")),
            "measurement_date": cv.to_date(row.get("measurement_date")),
            "bank_account_no": cv.text(row.get("bank_account_no"), 50),
            "bank_name": cv.text(row.get("bank_name"), 150),
            "bank_ifsc": cv.text(row.get("ifsc_code"), 20),
            "note": cv.text(row.get("note")),
            "is_active": active,
            "disabled_at": None
            if active
            else (cv.local_to_utc(disabled_on, ctx.tz, time(0, 0)) if disabled_on else None),
            "disable_reason_id": None
            if active
            else await ctx.idmap.get(
                "disable_reason", cv.int_or_none(row.get("dis_reason")) or None
            ),
            "disabled_reason": None if active else cv.text(row.get("dis_note")),
            "custom_fields": custom.get(sid, {}),
        }
        for pic in ("image", "father_pic", "mother_pic", "guardian_pic"):
            if cv.text(row.get(pic)):
                state["photos"] += 1
        student_items.append((sid, values))
        fkey = _family_key(row)
        parent = cv.int_or_none(row.get("parent_id")) or 0
        is_first = parent <= 0 or state["first_child"].get(parent) == sid
        if is_first:
            family_rows[fkey] = _guardian_values(row)
        elif fkey not in family_rows and await ctx.idmap.get("guardian", fkey) is None:
            # The family's first student failed to load: use this sibling's details.
            family_rows[fkey] = _guardian_values(row)

    student_ids = await ctx.upsert(
        "student",
        Student,
        student_items,
        adopt=state["target_adm"],
        adopt_key=lambda v: v["admission_no"],
    )
    guardian_ids = await ctx.upsert("guardian", Guardian, list(family_rows.items()))

    links = []
    for row in batch:
        sid = str(row["id"])
        if sid not in student_ids:
            continue
        gid = guardian_ids.get(_family_key(row)) or await ctx.idmap.get(
            "guardian", _family_key(row)
        )
        if gid is None:
            continue
        links.append(
            (
                sid,
                {"student_id": student_ids[sid], "guardian_id": gid, "is_primary": True},
            )
        )
    existing_links = {
        f"{s}": int(i)
        for s, i in await ctx.session.execute(
            select(StudentGuardian.student_id, StudentGuardian.id).where(
                StudentGuardian.is_primary.is_(True),
                StudentGuardian.student_id.in_([v["student_id"] for _, v in links] or [0]),
            )
        )
    }
    await ctx.upsert(
        "student_guardian",
        StudentGuardian,
        links,
        adopt=existing_links,
        adopt_key=lambda v: f"{v['student_id']}",
    )


async def _enrollments(ctx: Context, student_ids: list[int], state: dict[str, Any]) -> None:
    from app.modules.core_students.models import Enrollment

    if not student_ids:
        return
    rows = ctx.legacy.query(
        "SELECT ss.id, ss.student_id, ss.session_id, ss.class_id, ss.section_id, ss.is_leave,"
        " ss.is_alumni, ss.default_login, s.roll_no"
        " FROM student_session ss JOIN students s ON s.id = ss.student_id"
        " WHERE ss.student_id IN :ids ORDER BY ss.student_id, ss.id",
        {"ids": student_ids},
    )
    by_student: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_student[int(r["student_id"])].append(r)

    items = []
    aliases: list[tuple[str, str]] = []
    for legacy_student, sessions in by_student.items():
        new_student = await ctx.idmap.get("student", legacy_student)
        if new_student is None:
            for r in sessions:
                ctx.skip(
                    "enrollment",
                    "student_session",
                    r["id"],
                    "missing_parent",
                    "Student not migrated",
                )
            continue
        per_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for r in sessions:
            year = await ctx.idmap.get("academic_year", r.get("session_id"))
            if year is None:
                ctx.skip(
                    "enrollment",
                    "student_session",
                    r["id"],
                    "missing_parent",
                    "Session not migrated",
                )
                continue
            per_year[year].append(r)
        ordered = sorted(per_year, key=lambda y: state["years"].get(y) or date.min)
        for pos, year in enumerate(ordered):
            group = sorted(per_year[year], key=lambda r: (-int(r["default_login"] or 0), r["id"]))
            kept = group[0]
            for extra in group[1:]:
                aliases.append((str(extra["id"]), str(kept["id"])))
                ctx.warn(
                    "enrollment",
                    "student_session",
                    extra["id"],
                    "multi_class_merged",
                    f"Second enrolment in the same session merged into {kept['id']}",
                )
            cs = await ensure_class_section(ctx, kept.get("class_id"), kept.get("section_id"))
            if cs is None:
                ctx.skip(
                    "enrollment",
                    "student_session",
                    kept["id"],
                    "missing_parent",
                    "Class or section not migrated",
                )
                continue
            is_last = pos == len(ordered) - 1
            if int(kept.get("is_alumni") or 0):
                status = "alumni"
            elif int(kept.get("is_leave") or 0):
                status = "left"
            elif not is_last:
                status = "promoted"
            else:
                status = "active"
            roll = cv.text(kept.get("roll_no"), 20) if is_last else None
            if roll:
                holder = state["rolls"].get((year, cs, roll))
                mine = await ctx.idmap.get("enrollment", kept["id"])
                if holder is not None and holder != mine:
                    ctx.warn(
                        "enrollment",
                        "student_session",
                        kept["id"],
                        "roll_no_dropped",
                        "Roll number already used in this class-section and year",
                    )
                    roll = None
            values = {
                "student_id": new_student,
                "academic_year_id": year,
                "class_section_id": cs,
                "roll_no": roll,
                "status": status,
                "enrolled_on": None,
                "left_on": None,
            }
            items.append((kept["id"], values))
    existing = {
        f"{s}:{y}": int(i)
        for s, y, i in await ctx.session.execute(
            select(Enrollment.student_id, Enrollment.academic_year_id, Enrollment.id).where(
                Enrollment.student_id.in_([v["student_id"] for _, v in items] or [0])
            )
        )
    }
    # Clear roll numbers first so reruns that move numbers around never collide mid-update.
    mapped = await ctx.upsert(
        "enrollment",
        Enrollment,
        [(lid, {**v, "roll_no": None}) for lid, v in items],
        adopt=existing,
        adopt_key=lambda v: f"{v['student_id']}:{v['academic_year_id']}",
    )
    with_roll = [(lid, v) for lid, v in items if v["roll_no"]]
    for lid, v in with_roll:
        state["rolls"][(v["academic_year_id"], v["class_section_id"], v["roll_no"])] = mapped[
            str(lid)
        ]
    if with_roll:
        await ctx.session.execute(
            Enrollment.__table__.update()
            .where(Enrollment.__table__.c.id == bindparam("eid"))
            .values(roll_no=bindparam("roll")),
            [{"eid": mapped[str(lid)], "roll": v["roll_no"]} for lid, v in with_roll],
        )
    enrollment_map = await ctx.idmap.load("enrollment")
    await ctx.idmap.put_many(
        "enrollment",
        [(dup, enrollment_map[kept]) for dup, kept in aliases if kept in enrollment_map],
    )
