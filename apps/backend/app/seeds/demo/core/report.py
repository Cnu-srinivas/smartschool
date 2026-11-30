"""The printed summary and ``docs/rewrite/DEMO_DATA.md``."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from app.seeds.demo.context import DEMO_PASSWORD, DemoContext

if TYPE_CHECKING:
    from app.seeds.demo import DemoReport

# (what, where to see it in the UI, which login)
EDGE_CASES: list[tuple[str, str, str]] = [
    ("Forced password change at first sign-in", "Sign in", "demo.newhire"),
    ("Disabled staff account: sign-in refused (account_disabled)", "Sign in", "demo.disabled"),
    ("Disabled student with a reason: sign-in refused", "Sign in; Students > Disabled students",
     "demo.student.disabled / demo.admin"),
    ("Custom role with only examination permissions (other menus hidden, APIs 403)",
     "Sidebar, Examinations", "demo.limited"),
    ("Parent with two children in different classes (child switcher)",
     "Portal header child switcher", "demo.parent"),
    ("Sibling families (2-3 children share one family record)",
     "Students > student profile > Siblings", "demo.admin"),
    ("Promotion history: two enrollments per promoted student",
     "Students > profile > Enrollment history", "demo.admin"),
    ("Repeaters (same class two years running)", "Students > profile; Promote Students",
     "demo.admin"),
    ("Students who left last year and last year's Class 10 alumni", "Alumni; Students search",
     "demo.admin"),
    ("Late joiner (enrolled 10 days ago: not on earlier attendance sheets)",
     "Attendance > Class 2-B", "demo.admin"),
    ("Multi-class student (Class 9-B, also attends Class 10-A)",
     "Multi Class; Attendance > Class 10-A", "demo.admin / demo.student.multiclass"),
    ("Clash-free timetables (the service rejects teacher/room double booking)",
     "Academics > Class Timetable / Teacher Timetable", "demo.teacher"),
    ("Online admissions in every state (submitted, approved -> student, rejected with reason)",
     "Front Office > Online Admission", "demo.receptionist"),
    ("Attendance window: school holidays block the sheet; weekends are weekly off; "
     "dates older than 7 days are locked for teachers", "Attendance > Student Attendance",
     "demo.teacher"),
    ("Student with ~60% attendance and two failed subjects", "Attendance report; Exam result",
     "demo.student.weak / demo.teacher"),
    ("Student leave: pending, approved (shows as Leave on the sheet), rejected; applied from "
     "the portal", "Attendance > Approve Leave; Portal > Apply Leave",
     "demo.teacher / demo.parent"),
    ("Term 1 published with absent/exempt marks and a rank tie; Term 2 unpublished with "
     "partial marks; weighted consolidated result", "Examinations > Exam Result / Marksheet",
     "demo.teacher / demo.limited"),
    ("Overdue fees with a late fine, partial payments, several payment methods",
     "Fees > Collect Fees", "demo.accountant / demo.student.fees"),
    ("Reversed payment (with reason) excluded from totals", "Fees > Search Payments",
     "demo.accountant"),
    ("Offline bank-slip payments: pending, approved, rejected", "Payments > Offline",
     "demo.accountant"),
    ("Opening balance carried forward from last year", "Fees > Collect Fees (opening balance)",
     "demo.accountant"),
    ("Discounts: sibling 10%, staff ward fixed, merit", "Fees > Discounts; Collect Fees",
     "demo.accountant"),
    ("Staff leave: pending, approved, rejected; one applied by the teacher (self-service)",
     "HR > Approve Leave; My Leaves", "demo.principal / demo.teacher"),
    ("Payroll: last month paid (posted as expense), this month draft", "HR > Payroll; Expenses",
     "demo.accountant"),
    ("GPA class test (10-point scale, dense ranks) published for Class 9-A",
     "Examinations > Exam Result", "demo.nisha"),
    ("Admission numbers: explicit for seeded students, automatic for new admissions",
     "Students > Student Admission; Settings", "demo.admin"),
    ("Notices: staff-only, students and parents, expired, scheduled for the future",
     "Communicate > Notice Board; Portal notices", "demo.admin / demo.parent"),
]  # fmt: skip


def logins_table(ctx: DemoContext, *, markdown: bool) -> list[str]:
    rows = [(u.username, u.role or u.user_type, u.full_name, u.purpose) for u in ctx.users]
    if markdown:
        lines = ["| Username | Role | Name | What it demonstrates |", "|---|---|---|---|"]
        lines += [f"| `{a}` | {b} | {c} | {d} |" for a, b, c, d in rows]
        return lines
    width = max((len(r[0]) for r in rows), default=8)
    role_w = max((len(r[1]) for r in rows), default=4)
    lines = [f"{'USERNAME':<{width}}  {'ROLE':<{role_w}}  PURPOSE"]
    lines += [f"{a:<{width}}  {b:<{role_w}}  {d}" for a, b, _c, d in rows]
    return lines


def write_demo_doc(report: DemoReport, path: Path) -> None:
    ctx = report.ctx
    lines = [
        "# Demo data",
        "",
        "`uv run python -m app.seeds.demo` (in `apps/backend`) fills the **dev** database with "
        "a realistic, deterministic demo school: *Green Valley Public School*. It refuses to "
        "run with `APP_ENV=production` and when demo data already exists; "
        "`--reset --yes` wipes the whole database (drop schema + `alembic upgrade head`), "
        "re-runs the base seeds and seeds again. `--today YYYY-MM-DD` moves every date "
        "(attendance window, due dates, payroll months) relative to that day; `--core-only` "
        "skips the extended seeders.",
        "",
        "Email and SMS are never delivered: the runner forces the console senders and the "
        "inline job queue, and ignores admin-saved providers. Messages appear in "
        "Communicate > Email/SMS Log only.",
        "",
        f"Every demo login uses the password **`{DEMO_PASSWORD}`** (dev only). The superadmin "
        "from `.env` (`FIRST_SUPERADMIN_*`) also exists.",
        "",
        "## Logins",
        "",
        *logins_table(ctx, markdown=True),
        "",
        "## What is seeded",
        "",
        "| Seeder | Counts | Time |",
        "|---|---|---|",
    ]
    for r in report.results:
        counts = ", ".join(f"{k}: {v}" for k, v in r.counts.items())
        lines.append(f"| `{r.name}` | {counts} | {r.seconds:.1f}s |")
    lines += [
        "",
        f"Last run: today = {ctx.today.isoformat()}, total {report.seconds:.0f}s"
        + ("" if report.extended_loaded else " (core only)")
        + ".",
        "",
        "## Edge cases and where to see them",
        "",
        "| Case | Where | Login |",
        "|---|---|---|",
        *[f"| {a} | {b} | `{c}` |" for a, b, c in EDGE_CASES],
        "",
        "## Extended modules",
        "",
        "Library, transport, hostel, front office, homework and the other later-phase modules "
        "are seeded by `app/seeds/demo/extended/`; see [demo/extended.md](demo/extended.md).",
        "",
        "## Notes",
        "",
        "- The data is generated from `random.Random(20261020)`; two runs on an empty "
        "database with the same `--today` produce the same rows.",
        "- Names, addresses, phone numbers and emails are invented "
        "(emails use the reserved `.example` domain).",
        "- Tests: `TEST_DATABASE_URL=.../test_demo_core uv run pytest "
        "tests/seeds/test_demo_core.py` (about 30 s).",
        "- `--today` must not be in the future: attendance, payments and payroll services "
        "use the wall clock and refuse future dates.",
        "- `uv run` waits for uv's project lock while another `uv run` (a long pytest, "
        "`uvicorn --reload`) holds it; if the command seems to hang before printing anything, "
        "run `.venv/bin/python -m app.seeds.demo ...` instead.",
        "- Not seeded: online payment intents (an intent needs an enabled gateway, which "
        "needs real provider credentials) and draft online admissions (the module has no "
        "draft state).",
        "- Bulk counter payments use `fees.collection.record_payment` (what `collect` wraps), "
        "so only the five most recent payments send a 'payment received' message.",
        "- Promotion stamps `enrolled_on` with the wall-clock date; the seeder aligns "
        "`enrolled_on`/`left_on` with the academic-year boundaries afterwards (direct "
        "column update, no business rule involved).",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
