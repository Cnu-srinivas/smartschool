"""Seeded synthetic legacy Smart School data (MySQL), for the migration tests.

``load_schema`` creates a fresh database from the legacy install SQL; ``generate`` fills it
with a small but realistic school:

- 2 sessions (2024-25, 2025-26) with promotion, 3 leavers, 2 alumni, 2 new admissions and
  one multi-class student; 4 classes x 2 sections; 3 subjects; subject groups;
- 48 students in 39 families (siblings share ``parent_id``), student + parent logins with
  legacy **plain-text** passwords (the test asserts they never reach the target);
- 6 staff with bcrypt-style hashes, departments, designations, roles incl. a custom role;
- daily attendance (with a duplicate day), leave requests, staff attendance;
- one exam group/exam with papers and marks (incl. absent);
- fee types/groups/masters, per-student fees, deposits whose ``amount_detail`` JSON holds
  several partial payments with discounts and fines, an overpayment, an invalid JSON row, a
  transport deposit and carried-forward balances ("Balance Master");
- income/expense heads and entries, payslips with allowances/deductions, templates.

``generate`` returns :class:`Facts`, figures computed independently in Python (Decimal).
"""

from __future__ import annotations

import json
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymysql

LEGACY_SQL = Path(__file__).resolve().parents[4] / "application/controllers/install/database.sql"
SESSION_A, SESSION_B = 20, 21  # seeded ids of 2024-25 and 2025-26
PLAINTEXT_PASSWORD_PREFIX = "Plain!Legacy"  # every legacy student/parent password starts so
D = Decimal


def connect(host: str, port: int, user: str, password: str, database: str | None = None):
    return pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        charset="utf8mb4",
        autocommit=True,
        client_flag=pymysql.constants.CLIENT.MULTI_STATEMENTS,
    )


def load_schema(host: str, port: int, user: str, password: str, database: str) -> None:
    """Drop/create ``database`` and load the legacy install SQL into it."""
    conn = connect(host, port, user, password)
    try:
        with conn.cursor() as cur:
            cur.execute("SET SESSION lock_wait_timeout = 60")  # fail fast, never hang
            cur.execute(f"DROP DATABASE IF EXISTS `{database}`")
            cur.execute(f"CREATE DATABASE `{database}` CHARACTER SET utf8mb4")
            cur.execute(f"USE `{database}`")
            cur.execute("SET SESSION sql_mode = ''")
            cur.execute(LEGACY_SQL.read_text(encoding="utf-8"))
            while cur.nextset():
                pass
    finally:
        conn.close()


@dataclass
class Facts:
    students: int = 0
    families: int = 0
    student_sessions: int = 0
    multi_class_rows: int = 0
    student_logins: int = 0
    parent_logins: int = 0
    staff: int = 0
    collected: dict[int, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    fines: dict[int, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    payment_entries: int = 0  # entries with amount + fine > 0, excluding bad/transport rows
    invalid_json_deposits: int = 0
    transport_collected: Decimal = field(default_factory=Decimal)
    overpaid_entries: int = 0
    carried: dict[int, Decimal] = field(default_factory=dict)  # student id -> balance
    receipts: list[str] = field(default_factory=list)
    attendance_days: int = 0
    marks: int = 0
    income_total: Decimal = field(default_factory=Decimal)
    expense_total: Decimal = field(default_factory=Decimal)
    payroll_net: Decimal = field(default_factory=Decimal)
    plaintext_passwords: list[str] = field(default_factory=list)


class Gen:
    def __init__(self, conn: Any, seed: int) -> None:
        self.conn = conn
        self.rnd = random.Random(seed)
        self.facts = Facts()

    def ins(self, table: str, row: dict[str, Any]) -> int:
        cols = ", ".join(f"`{c}`" for c in row)
        marks = ", ".join(["%s"] * len(row))
        with self.conn.cursor() as cur:
            cur.execute(f"INSERT INTO `{table}` ({cols}) VALUES ({marks})", list(row.values()))
            return int(cur.lastrowid)

    def exe(self, sql: str, args: Any = None) -> None:
        with self.conn.cursor() as cur:
            cur.execute(sql, args)


def generate(conn: Any, seed: int = 42) -> Facts:
    g = Gen(conn, seed)
    rnd = g.rnd
    f = g.facts
    g.exe("SET SESSION sql_mode = ''")
    g.exe("SET FOREIGN_KEY_CHECKS = 0")
    g.exe(
        "UPDATE sch_settings SET name = 'Green Valley School', timezone = 'Asia/Kolkata',"
        " session_id = %s, start_month = '4', adm_auto_insert = 1, adm_prefix = 'GV',"
        " adm_start_from = '100', adm_no_digit = 4",
        (SESSION_B,),
    )

    # --- academics --------------------------------------------------------------------
    classes = [g.ins("classes", {"class": f"Class {i}", "is_active": "yes"}) for i in (1, 2, 3, 4)]
    g.ins("classes", {"class": "class 1", "is_active": "yes"})  # duplicate name (merged)
    sections = [g.ins("sections", {"section": s, "is_active": "yes"}) for s in ("A", "B")]
    cs_ids = {}
    for c in classes:
        for s in sections:
            cs_ids[(c, s)] = g.ins(
                "class_sections", {"class_id": c, "section_id": s, "is_active": "yes"}
            )
    subjects = [
        g.ins("subjects", {"name": n, "code": code, "type": t, "is_active": "yes"})
        for n, code, t in (
            ("English", "ENG", "Theory"),
            ("Mathematics", "MAT", "Theory"),
            ("Science", "SCI", "Practical"),
        )
    ]
    g.ins("subjects", {"name": "Art", "code": "ENG", "type": "Theory", "is_active": "yes"})
    for sess in (SESSION_A, SESSION_B):
        grp = g.ins("subject_groups", {"name": "Core", "session_id": sess})
        for sub in subjects:
            g.ins(
                "subject_group_subjects",
                {"subject_group_id": grp, "session_id": sess, "subject_id": sub},
            )
        for cs in cs_ids.values():
            g.ins(
                "subject_group_class_sections",
                {
                    "subject_group_id": grp,
                    "class_section_id": cs,
                    "session_id": sess,
                    "is_active": 1,
                },
            )
    cats = [g.ins("categories", {"category": n, "is_active": "yes"}) for n in ("General", "OBC")]
    houses = [
        g.ins("school_houses", {"house_name": n, "description": "", "is_active": "yes"})
        for n in ("Red", "Blue")
    ]
    reason = g.ins("disable_reason", {"reason": "Transferred"})
    field_id = g.ins(
        "custom_fields",
        {
            "name": "Bus Stop",
            "belong_to": "students",
            "type": "input",
            "visible_on_table": 0,
            "is_active": 1,
        },
    )

    # --- staff ------------------------------------------------------------------------
    dept = [
        g.ins("department", {"department_name": n, "is_active": "yes"})
        for n in ("Academics", "Accounts")
    ]
    desig = [
        g.ins("staff_designation", {"designation": n, "is_active": "yes"})
        for n in ("Teacher", "Accountant", "Principal")
    ]
    coordinator = g.ins(
        "roles", {"name": "Coordinator", "is_active": 0, "is_system": 0, "is_superadmin": 0}
    )
    g.ins(
        "roles_permissions",
        {
            "role_id": coordinator,
            "perm_cat_id": 1,
            "can_view": 1,
            "can_add": 1,
            "can_edit": 0,
            "can_delete": 0,
        },
    )
    g.ins(
        "roles_permissions",
        {
            "role_id": coordinator,
            "perm_cat_id": 15,
            "can_view": 1,
            "can_add": 1,
            "can_edit": 1,
            "can_delete": 0,
        },
    )
    staff_rows = [
        ("9000", "Super", "Admin", 7, 1, 2, "super@gv.test"),
        ("T001", "Asha", "Rao", 2, 0, 0, "asha@gv.test"),
        ("T002", "Vikram", "Iyer", 2, 0, 0, "vikram@gv.test"),
        ("A001", "Meena", "Das", 3, 1, 1, "meena@gv.test"),
        ("C001", "Ravi", "Kumar", coordinator, 0, 2, "ravi@gv.test"),
        ("T003", "Old", "Teacher", 2, 0, 0, "asha@gv.test"),  # duplicate email, disabled
    ]
    staff_ids = []
    for i, (emp, first, last, role, d, dg, email) in enumerate(staff_rows):
        sid = g.ins(
            "staff",
            {
                "employee_id": emp,
                "name": first,
                "surname": last,
                "department": dept[d],
                "designation": desig[dg],
                "email": email,
                "gender": "Female" if i % 2 else "Male",
                "dob": f"1985-01-{i + 1:02d}",
                "marital_status": "Married",
                "date_of_joining": "2015-06-01",
                "basic_salary": 30000 + 1000 * i,
                "contract_type": "permanent",
                "password": "$2y$10$" + "abcdefghijklmnopqrstuv" + f"{i:031d}",
                "is_active": 0 if emp == "T003" else 1,
                "lang_id": 4,
                "contact_no": f"98000000{i:02d}",
                "image": "photo.jpg" if i == 1 else "",
            },
        )
        staff_ids.append(sid)
        g.ins("staff_roles", {"role_id": role, "staff_id": sid, "is_active": 1})
    f.staff = len(staff_ids)
    g.ins(
        "class_teacher",
        {
            "session_id": SESSION_B,
            "class_id": classes[1],
            "section_id": sections[0],
            "staff_id": staff_ids[1],
        },
    )

    # --- students, families, logins ------------------------------------------------------
    students: list[dict[str, Any]] = []
    sid_counter = 0
    family_sizes = [3, 3, 2, 2, 2, 2, 2] + [1] * 32  # 7 sibling families + 32 single = 48
    rnd.shuffle(family_sizes)
    first_names = [
        "Aarav",
        "Diya",
        "Kabir",
        "Isha",
        "Rohan",
        "Meera",
        "Arjun",
        "Anaya",
        "Vihaan",
        "Sara",
        "Aditya",
        "Riya",
        "Kiaan",
        "Myra",
        "Reyansh",
    ]
    for fam_no, size in enumerate(family_sizes):
        parent_password = f"{PLAINTEXT_PASSWORD_PREFIX}P{fam_no:03d}"
        f.plaintext_passwords.append(parent_password)
        parent_user = g.ins(
            "users",
            {
                "user_id": 0,
                "username": f"parent{fam_no + 1}",
                "password": parent_password,
                "childs": "",
                "role": "parent",
                "lang_id": 4,
                "verification_code": "",
                "is_active": "yes",
            },
        )
        f.parent_logins += 1
        f.families += 1
        children = []
        for _ in range(size):
            sid_counter += 1
            adm = f"GV{sid_counter:04d}"
            if sid_counter == 7:
                adm = "GV0006"  # duplicate admission number -> generated LEGACY-<id>
            row = {
                "parent_id": parent_user,
                "admission_no": adm,
                "roll_no": str(sid_counter),
                "admission_date": "2024-04-01",
                "firstname": rnd.choice(first_names),
                "lastname": f"Family{fam_no}",
                "gender": rnd.choice(["Male", "Female"]),
                "dob": f"201{rnd.randint(2, 8)}-0{rnd.randint(1, 9)}-1{rnd.randint(0, 9)}",
                "email": f"s{sid_counter}@gv.test" if sid_counter % 3 else "",
                "mobileno": f"97000{sid_counter:05d}",
                "category_id": str(rnd.choice(cats)),
                "school_house_id": rnd.choice(houses),
                "blood_group": rnd.choice(["O+", "B+", "?"]),
                "guardian_is": "father",
                "father_name": f"Father {fam_no}",
                "father_phone": f"96000{fam_no:05d}",
                "mother_name": f"Mother {fam_no}",
                "guardian_name": f"Father {fam_no}",
                "guardian_relation": "Father",
                "guardian_phone": f"96000{fam_no:05d}",
                "guardian_email": f"family{fam_no}@gv.test",
                "is_active": "yes",
                "height": "132 cm",
                "weight": "30",
                "rte": "No",
                "dis_reason": 0,
                "image": "student.jpg" if sid_counter % 5 == 0 else "",
            }
            new_id = g.ins("students", row)
            row["id"] = new_id
            students.append(row)
            children.append(new_id)
            password = f"{PLAINTEXT_PASSWORD_PREFIX}S{new_id:03d}"
            f.plaintext_passwords.append(password)
            g.ins(
                "users",
                {
                    "user_id": new_id,
                    "username": f"std{new_id}",
                    "password": password,
                    "childs": "",
                    "role": "student",
                    "lang_id": 4,
                    "verification_code": "",
                    "is_active": "yes",
                },
            )
            f.student_logins += 1
            g.ins(
                "custom_field_values",
                {
                    "belong_table_id": new_id,
                    "custom_field_id": field_id,
                    "field_value": f"Stop {new_id % 4}",
                },
            )
        g.exe(
            "UPDATE users SET childs = %s WHERE id = %s",
            (",".join(map(str, children)), parent_user),
        )
    # an orphan parent login (no children)
    g.ins(
        "users",
        {
            "user_id": 0,
            "username": "parent_orphan",
            "password": "x",
            "childs": "",
            "role": "parent",
            "lang_id": 4,
            "verification_code": "",
            "is_active": "yes",
        },
    )
    f.students = len(students)
    disabled = students[-1]
    g.exe(
        "UPDATE students SET is_active = 'no', dis_reason = %s, dis_note = 'Moved city',"
        " disable_at = '2025-08-01' WHERE id = %s",
        (reason, disabled["id"]),
    )

    # --- enrolments: session A (all but 2), promotion to B ---------------------------------
    ss_a: dict[int, int] = {}
    ss_b: dict[int, int] = {}
    class_a: dict[int, int] = {}
    newcomers = {students[0]["id"], students[1]["id"]}
    leavers = set()
    alumni = set()
    for idx, st in enumerate(students):
        sid = st["id"]
        if sid in newcomers:
            continue
        c = classes[idx % 4]
        sec = sections[idx % 2]
        class_a[sid] = c
        is_alumni = 1 if c == classes[3] and len(alumni) < 2 else 0
        is_leave = (
            1 if not is_alumni and c != classes[3] and len(leavers) < 3 and idx % 7 == 3 else 0
        )
        if is_alumni:
            alumni.add(sid)
        if is_leave:
            leavers.add(sid)
        ss_a[sid] = g.ins(
            "student_session",
            {
                "session_id": SESSION_A,
                "student_id": sid,
                "class_id": c,
                "section_id": sec,
                "is_alumni": is_alumni,
                "is_leave": is_leave,
                "is_active": "no",
                "default_login": 0,
            },
        )
    for idx, st in enumerate(students):
        sid = st["id"]
        if sid in leavers or sid in alumni:
            continue
        if sid in newcomers:
            c = classes[0]
        else:
            prev = classes.index(class_a[sid])
            if prev == 3:
                continue  # class 4 non-alumni: not continuing either (left without flag)
            c = classes[prev + 1]
        sec = sections[idx % 2]
        ss_b[sid] = g.ins(
            "student_session",
            {
                "session_id": SESSION_B,
                "student_id": sid,
                "class_id": c,
                "section_id": sec,
                "is_alumni": 0,
                "is_leave": 0,
                "is_active": "yes",
                "default_login": 1,
            },
        )
    multi = students[5]["id"] if students[5]["id"] in ss_b else next(iter(ss_b))
    g.ins(
        "student_session",
        {
            "session_id": SESSION_B,
            "student_id": multi,
            "class_id": classes[2],
            "section_id": sections[1],
            "is_alumni": 0,
            "is_leave": 0,
            "is_active": "yes",
            "default_login": 0,
        },
    )
    f.multi_class_rows = 1
    f.student_sessions = len(ss_a) + len(ss_b) + 1

    # --- attendance -------------------------------------------------------------------------
    start = date(2025, 7, 1)
    days = [
        start + timedelta(days=i) for i in range(12) if (start + timedelta(days=i)).weekday() < 5
    ]
    seen_days = set()
    for sid, ss in ss_b.items():
        for day in days:
            typ = rnd.choices([1, 3, 4, 6, 2], weights=[70, 8, 12, 5, 5])[0]
            g.ins(
                "student_attendences",
                {
                    "student_session_id": ss,
                    "date": day.isoformat(),
                    "attendence_type_id": typ,
                    "remark": "",
                    "in_time": "08:05:00" if typ != 4 else None,
                    "biometric_attendence": 1 if sid % 9 == 0 else 0,
                },
            )
            seen_days.add((ss, day))
    dup_ss = next(iter(ss_b.values()))
    g.ins(
        "student_attendences",
        {
            "student_session_id": dup_ss,
            "date": days[0].isoformat(),
            "attendence_type_id": 4,
            "remark": "corrected",
        },
    )
    for ss in list(ss_a.values())[:10]:
        g.ins(
            "student_attendences",
            {"student_session_id": ss, "date": "2024-07-01", "attendence_type_id": 1, "remark": ""},
        )
        seen_days.add((ss, date(2024, 7, 1)))
    f.attendance_days = len(seen_days)
    some = list(ss_b.values())[:3]
    for i, ss in enumerate(some):
        g.ins(
            "student_applyleave",
            {
                "student_session_id": ss,
                "from_date": "2025-07-14",
                "to_date": "2025-07-15",
                "apply_date": "2025-07-10",
                "status": i,
                "reason": "Family function",
                "approve_by": staff_ids[1] if i else None,
                "approve_date": "2025-07-11" if i else None,
                "request_type": 0,
            },
        )
    for sid in staff_ids:
        for day in days[:5]:
            g.ins(
                "staff_attendance",
                {
                    "date": day.isoformat(),
                    "staff_id": sid,
                    "staff_attendance_type_id": rnd.choice([1, 1, 1, 2, 3, 6]),
                    "remark": "",
                    "is_active": 1,
                    "created_at": f"{day} 09:00:00",
                },
            )

    # --- exams --------------------------------------------------------------------------------
    for name, frm, upto, point in (
        ("A+", 100, 90, 4.0),
        ("A", 89.99, 75, 3.5),
        ("B", 74.99, 50, 3.0),
        ("F", 49.99, 0, 0.0),
    ):
        g.ins(
            "grades",
            {
                "exam_type": "basic_system",
                "name": name,
                "point": point,
                "mark_from": frm,
                "mark_upto": upto,
                "is_active": "yes",
            },
        )
    g.ins("mark_divisions", {"name": "First", "percentage_from": 60, "percentage_to": 100})
    g.ins("mark_divisions", {"name": "Second", "percentage_from": 45, "percentage_to": 59.99})
    grp = g.ins("exam_groups", {"name": "Term Exams", "exam_type": "basic_system", "is_active": 1})
    exam = g.ins(
        "exam_group_class_batch_exams",
        {
            "exam": "Term 1",
            "passing_percentage": 35,
            "session_id": SESSION_B,
            "exam_group_id": grp,
            "use_exam_roll_no": 1,
            "is_publish": 1,
            "is_rank_generated": 1,
            "is_active": 1,
        },
    )
    g.ins(
        "exam_group_exam_connections",
        {"exam_group_id": grp, "exam_group_class_batch_exams_id": exam, "exam_weightage": 100},
    )
    papers = [
        g.ins(
            "exam_group_class_batch_exam_subjects",
            {
                "exam_group_class_batch_exams_id": exam,
                "subject_id": sub,
                "date_from": f"2025-09-1{i}",
                "time_from": "10:00:00",
                "duration": "90",
                "room_no": f"R{i}",
                "max_marks": 100,
                "min_marks": 35,
                "credit_hours": 0,
            },
        )
        for i, sub in enumerate(subjects)
    ]
    examinees = [(sid, ss) for sid, ss in ss_b.items() if sid % 2 == 0][:12]
    for n, (sid, ss) in enumerate(examinees):
        est = g.ins(
            "exam_group_class_batch_exam_students",
            {
                "exam_group_class_batch_exam_id": exam,
                "student_id": sid,
                "student_session_id": ss,
                "roll_no": 1000 + n,
                "rank": n + 1,
            },
        )
        for p in papers:
            absent = (n + p) % 11 == 0
            g.ins(
                "exam_group_exam_results",
                {
                    "exam_group_class_batch_exam_student_id": est,
                    "exam_group_class_batch_exam_subject_id": p,
                    "attendence": "absent" if absent else "present",
                    "get_marks": 0 if absent else round(rnd.uniform(20, 99), 2),
                    "note": "",
                },
            )
            f.marks += 1

    # --- fees -----------------------------------------------------------------------------------
    tuition = g.ins(
        "feetype", {"type": "Tuition", "code": "TUI", "is_system": 0, "is_active": "no"}
    )
    library = g.ins(
        "feetype", {"type": "Library", "code": "LIB", "is_system": 0, "is_active": "no"}
    )
    admission = g.ins("feetype", {"type": "Admission", "code": "ADM", "is_system": 0})
    balance_type = g.ins(
        "feetype", {"type": "Previous Session Balance", "code": "PSB", "is_system": 1}
    )
    class_fees = g.ins("fee_groups", {"name": "Class Fees", "is_system": 0, "is_active": "no"})
    adm_fees = g.ins("fee_groups", {"name": "Admission Fees", "is_system": 0})
    balance_group = g.ins("fee_groups", {"name": "Balance Master", "is_system": 1})
    fsg_a = g.ins("fee_session_groups", {"fee_groups_id": class_fees, "session_id": SESSION_A})
    fsg_b = g.ins("fee_session_groups", {"fee_groups_id": class_fees, "session_id": SESSION_B})
    fsg_adm = g.ins("fee_session_groups", {"fee_groups_id": adm_fees, "session_id": SESSION_B})
    fsg_bal = g.ins("fee_session_groups", {"fee_groups_id": balance_group, "session_id": SESSION_B})
    lines: dict[int, list[tuple[int, Decimal]]] = {}

    def fgt(fsg: int, group: int, ftype: int, sess: int, amount: str, due: str, **fine: Any) -> int:
        lid = g.ins(
            "fee_groups_feetype",
            {
                "fee_session_group_id": fsg,
                "fee_groups_id": group,
                "feetype_id": ftype,
                "session_id": sess,
                "amount": amount,
                "due_date": due,
                **fine,
            },
        )
        lines.setdefault(fsg, []).append((lid, D(amount)))
        return lid

    fgt(
        fsg_a,
        class_fees,
        tuition,
        SESSION_A,
        "1000.00",
        "2024-05-10",
        fine_type="fix",
        fine_amount=50,
    )
    fgt(
        fsg_a,
        class_fees,
        library,
        SESSION_A,
        "200.50",
        "2024-06-10",
        fine_type="percentage",
        fine_percentage=5,
    )
    fgt(
        fsg_b,
        class_fees,
        tuition,
        SESSION_B,
        "1100.00",
        "2025-05-10",
        fine_type="fix",
        fine_amount=60,
    )
    fgt(fsg_b, class_fees, library, SESSION_B, "250.25", "2025-06-10")
    fgt(fsg_adm, adm_fees, admission, SESSION_B, "500.00", "2025-04-15", fine_type="cumulative")
    bal_line = g.ins(
        "fee_groups_feetype",
        {
            "fee_session_group_id": fsg_bal,
            "fee_groups_id": balance_group,
            "feetype_id": balance_type,
            "session_id": SESSION_B,
            "amount": 0,
            "due_date": "2025-06-30",
        },
    )

    sib10 = g.ins(
        "fees_discounts",
        {
            "session_id": SESSION_A,
            "name": "Sibling 10%",
            "code": "SIB10",
            "type": "percentage",
            "percentage": 10,
            "amount": 0,
            "is_active": "yes",
        },
    )
    g.ins(
        "fees_discounts",
        {
            "session_id": SESSION_B,
            "name": "Staff child",
            "code": "STAFF",
            "type": "fix",
            "amount": 100,
            "discount_limit": 5,
            "is_active": "yes",
        },
    )
    g.ins(
        "fees_discounts",
        {
            "session_id": SESSION_B,
            "name": "Zero",
            "code": "ZERO",
            "type": "fix",
            "amount": 0,
            "is_active": "yes",
        },
    )

    modes = ["Cash", "Cash", "upi", "Cheque", "Razorpay", "bank_payment", "card", "DD"]
    deposit_no = 0

    def pay(sfm: int, line: int, amount: Decimal, sess: int, n_entries: int) -> Decimal:
        """Deposit row with 1-3 entries; returns principal+discount applied to the line."""
        nonlocal deposit_no
        detail: dict[str, Any] = {}
        applied = D("0")
        remaining = amount
        for inv in range(1, n_entries + 1):
            part = (
                (remaining / (n_entries - inv + 1)).quantize(D("0.01"))
                if inv < n_entries
                else remaining
            )
            part = min(part, remaining)
            disc = D("25.00") if inv == 1 and rnd.random() < 0.3 else D("0")
            disc = min(disc, part)
            fine = D("15.50") if inv == n_entries and rnd.random() < 0.25 else D("0")
            year = 2024 if sess == SESSION_A else 2025
            detail[str(inv)] = {
                "amount": str(part - disc),
                "amount_discount": str(disc),
                "amount_fine": str(fine),
                "date": f"{year}-{5 + inv:02d}-{10 + inv}",
                "description": "",
                "collected_by": "Meena Das(A001)",
                "payment_mode": rnd.choice(modes),
                "received_by": str(staff_ids[3]),
                "inv_no": inv,
            }
            remaining -= part
            applied += part
        deposit_no += 1
        dep = g.ins(
            "student_fees_deposite",
            {
                "student_fees_master_id": sfm,
                "fee_groups_feetype_id": line,
                "amount_detail": json.dumps(detail),
                "is_active": "no",
            },
        )
        for inv, e in detail.items():
            total = D(e["amount"]) + D(e["amount_fine"])
            f.collected[sess] += total
            f.fines[sess] += D(e["amount_fine"])
            if total > 0:
                f.payment_entries += 1
                f.receipts.append(f"{dep}/{inv}")
            if D(e["amount_discount"]) > 0 and rnd.random() < 0.5:
                sfd = g.ins(
                    "student_fees_discounts",
                    {"student_session_id": 0, "fees_discount_id": sib10, "status": "applied"},
                )
                g.ins(
                    "student_applied_discounts",
                    {
                        "student_fees_deposite_id": dep,
                        "student_fees_discount_id": sfd,
                        "invoice_id": dep,
                        "sub_invoice_id": int(inv),
                    },
                )
        return applied

    balance_a: dict[int, Decimal] = {}
    for n, (sid, ss) in enumerate(ss_a.items()):
        sfm = g.ins(
            "student_fees_master",
            {"is_system": 0, "student_session_id": ss, "fee_session_group_id": fsg_a, "amount": 0},
        )
        owed = D("0")
        for line, amount in lines[fsg_a]:
            share = [D("1"), D("0.5"), D("0"), D("0.75")][n % 4]
            target = (amount * share).quantize(D("0.01"))
            covered = pay(sfm, line, target, SESSION_A, 1 + n % 3) if target > 0 else D("0")
            owed += amount - covered
        balance_a[sid] = owed
    # an overpaid line (legacy allowed it) and an invalid JSON row
    first_sfm = g.ins(
        "student_fees_master",
        {
            "is_system": 0,
            "student_session_id": ss_a[students[3]["id"]],
            "fee_session_group_id": fsg_a,
            "amount": 0,
        },
    )
    del first_sfm  # duplicate assignment of the same group: merged into the first invoice
    for sid, ss in ss_b.items():
        sfm = g.ins(
            "student_fees_master",
            {"is_system": 0, "student_session_id": ss, "fee_session_group_id": fsg_b, "amount": 0},
        )
        for n, (line, amount) in enumerate(lines[fsg_b]):
            if (sid + n) % 3:
                pay(sfm, line, (amount / 2).quantize(D("0.01")), SESSION_B, 1 + (sid % 2))
        if sid in newcomers:
            sfm_adm = g.ins(
                "student_fees_master",
                {
                    "is_system": 0,
                    "student_session_id": ss,
                    "fee_session_group_id": fsg_adm,
                    "amount": 0,
                },
            )
            pay(sfm_adm, lines[fsg_adm][0][0], D("500.00"), SESSION_B, 2)
        if sid in balance_a and balance_a[sid] > 0 and len(f.carried) < 6:
            bal_sfm = g.ins(
                "student_fees_master",
                {
                    "is_system": 1,
                    "student_session_id": ss,
                    "fee_session_group_id": fsg_bal,
                    "amount": str(balance_a[sid]),
                },
            )
            f.carried[sid] = balance_a[sid]
            if len(f.carried) == 1:
                pay(bal_sfm, bal_line, D("100.00"), SESSION_B, 1)
    over_ss = next(ss for sid, ss in ss_b.items() if sid not in newcomers)
    over_sfm = g.ins(
        "student_fees_master",
        {
            "is_system": 0,
            "student_session_id": over_ss,
            "fee_session_group_id": fsg_adm,
            "amount": 0,
        },
    )
    dep = g.ins(
        "student_fees_deposite",
        {
            "student_fees_master_id": over_sfm,
            "fee_groups_feetype_id": lines[fsg_adm][0][0],
            "amount_detail": json.dumps(
                {
                    "1": {
                        "amount": "450.00",
                        "amount_discount": "0",
                        "amount_fine": "0",
                        "date": "2025-05-01",
                        "payment_mode": "Cash",
                        "received_by": "",
                        "inv_no": 1,
                    },
                    "2": {
                        "amount": "120.00",
                        "amount_discount": "0",
                        "amount_fine": "0",
                        "date": "2025-05-20",
                        "payment_mode": "Cash",
                        "received_by": "",
                        "inv_no": 2,
                    },
                }
            ),
        },
    )
    f.collected[SESSION_B] += D("570.00")
    f.payment_entries += 2
    f.receipts += [f"{dep}/1", f"{dep}/2"]
    f.overpaid_entries = 1
    g.ins(
        "student_fees_deposite",
        {
            "student_fees_master_id": over_sfm,
            "fee_groups_feetype_id": 0,
            "amount_detail": "{not json",
        },
    )
    f.invalid_json_deposits = 1
    g.ins(
        "student_fees_deposite",
        {
            "student_transport_fee_id": 1,
            "amount_detail": json.dumps(
                {
                    "1": {
                        "amount": "300",
                        "amount_discount": "0",
                        "amount_fine": "0",
                        "date": "2025-06-01",
                        "payment_mode": "Cash",
                        "inv_no": 1,
                    }
                }
            ),
        },
    )
    f.transport_collected = D("300.00")
    g.ins(
        "offline_fees_payments",
        {
            "student_session_id": over_ss,
            "amount": 250,
            "payment_date": "2025-09-01",
            "is_active": "0",
        },
    )

    # --- income / expense ------------------------------------------------------------------------
    ih = g.ins(
        "income_head", {"income_category": "Donations", "is_active": "yes", "is_deleted": "no"}
    )
    g.ins("income_head", {"income_category": "donations", "is_active": "yes", "is_deleted": "no"})
    eh = g.ins(
        "expense_head", {"exp_category": "Electricity", "is_active": "yes", "is_deleted": "no"}
    )
    for i in range(5):
        amount = D("1234.56") + i
        g.ins(
            "income",
            {
                "income_head_id": ih,
                "name": f"Donation {i}",
                "invoice_no": f"IN{i}",
                "date": f"2025-0{i + 4}-05",
                "amount": str(amount),
                "is_deleted": "no",
            },
        )
        f.income_total += amount
        exp = D("800.10") + i
        g.ins(
            "expenses",
            {
                "exp_head_id": eh,
                "name": f"Bill {i}",
                "invoice_no": f"EB{i}",
                "date": f"2025-0{i + 4}-07",
                "amount": str(exp),
                "is_deleted": "no",
            },
        )
        f.expense_total += exp
    g.ins(
        "income",
        {
            "income_head_id": ih,
            "name": "Deleted",
            "date": "2025-04-01",
            "amount": "50",
            "is_deleted": "yes",
        },
    )
    g.ins(
        "expenses",
        {
            "exp_head_id": eh,
            "name": "Zero",
            "date": "2025-04-01",
            "amount": "0",
            "is_deleted": "no",
        },
    )

    # --- payroll ----------------------------------------------------------------------------------
    for sid in staff_ids[1:4]:
        for month, status in (("June", "paid"), ("July", "generated")):
            basic, allow, ded, tax = D("30000"), D("5000"), D("1500"), D("700")
            net = basic + allow - ded - tax
            ps = g.ins(
                "staff_payslip",
                {
                    "staff_id": sid,
                    "basic": str(basic),
                    "total_allowance": str(allow),
                    "total_deduction": str(ded),
                    "leave_deduction": 0,
                    "tax": str(tax),
                    "net_salary": str(net),
                    "status": status,
                    "month": month,
                    "year": "2025",
                    "payment_mode": "Cash" if status == "paid" else "",
                    "payment_date": "2025-06-30" if status == "paid" else "0000-00-00",
                    "remark": "",
                    "generated_by": staff_ids[3],
                },
            )
            f.payroll_net += net
            g.ins(
                "payslip_allowance",
                {
                    "payslip_id": ps,
                    "allowance_type": "HRA",
                    "amount": 5000,
                    "staff_id": sid,
                    "cal_type": "positive",
                },
            )
            g.ins(
                "payslip_allowance",
                {
                    "payslip_id": ps,
                    "allowance_type": "PF",
                    "amount": 1500,
                    "staff_id": sid,
                    "cal_type": "negative",
                },
            )

    # --- templates ----------------------------------------------------------------------
    g.ins(
        "email_template",
        {
            "title": "Holiday notice",
            "message": "Dear {{student_name}}, ...",
            "created_at": "2025-01-01",
        },
    )
    g.ins("sms_template", {"title": "Fee reminder", "message": "Fees due for {{student_name}}"})
    return f
