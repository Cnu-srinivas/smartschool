# Smart School rewrite

This folder holds a rewrite of the legacy PHP/CodeIgniter school ERP, which lives in the repo root in `application/`, `system/` and `backend/`. The top-level `backend/` folder is the legacy app's CSS/JS; it is not the new backend.

| Folder | What | Stack |
|---|---|---|
| [`backend/`](backend/README.md) | REST API, background jobs, migrations, seeds | FastAPI · Python 3.12 · SQLAlchemy 2 (async) · Alembic · PostgreSQL 17 · Redis/ARQ · uv |
| [`frontend/`](frontend/README.md) | Admin app and student/parent portal | Next.js 15 (App Router) · TypeScript strict · Tailwind v4 · shadcn/ui · TanStack Query/Table · next-intl |
| [`migration/`](migration/README.md) | One-off legacy MySQL → Postgres data migration | Typer CLI reusing the backend models |

Architecture and conventions: [`docs/rewrite/ARCHITECTURE.md`](../docs/rewrite/ARCHITECTURE.md). Per-module design notes: [`docs/rewrite/modules/`](../docs/rewrite/modules/).

## Run it

**Everything in Docker** (from the repo root):

```bash
docker compose up -d --build
```

This starts postgres, redis, mailpit, a one-shot `migrate` (runs migrations and seeds), the backend, the worker and the frontend. When it's up:

- App: http://localhost:3000
- API docs: http://localhost:8000/api/docs
- Captured emails: http://localhost:8025

**Locally, for development:**

```bash
# backend
cd apps/backend
uv sync
uv run alembic upgrade head
uv run python -m app.seeds
uv run uvicorn --factory app.main:create_app --reload --port 8000
uv run arq app.workers.worker.WorkerSettings        # background + scheduled jobs

# frontend (separate terminal)
cd apps/frontend
npm install
npm run dev                                          # http://localhost:3000
NEXT_PUBLIC_API_MOCKING=enabled npm run dev          # without a backend (mock data)
```

**Configuration** is in `apps/backend/.env`, which is git-ignored and filled with working dev values and generated secrets. `apps/backend/.env.example` lists every key with a comment. The frontend reads only `apps/frontend/.env.local` (`NEXT_PUBLIC_API_URL`).

**First sign-in:** the username is `superadmin`. The password is `FIRST_SUPERADMIN_PASSWORD` in `apps/backend/.env`; change it after signing in.

**Before production:**
- set `APP_ENV=production`, `COOKIE_SECURE=true` and `DEBUG=false`;
- use fresh secrets (the app refuses to start with weak ones);
- set real SMTP/SMS credentials;
- set `STORAGE_BACKEND=s3` if you need shared storage;
- add the payment gateway keys and webhook secrets.

## Checks

| Project | Commands |
|---|---|
| backend | `uv run ruff check && uv run ruff format --check && uv run mypy app/core && uv run pytest` |
| frontend | `npm run lint && npm run typecheck && npm run test && npm run build && npm run e2e` |
| migration | `uv run ruff check && uv run pytest` (needs the legacy MySQL test container; see its README) |

At handover (2026-10-20), all of these pass:

| Project | Result |
|---|---|
| backend | ruff, ruff format and mypy (`app/core`) are clean; 1,001 pytest tests pass |
| frontend | lint and typecheck are clean; 233 Vitest unit tests and 5 Playwright e2e tests pass; the production build produces 226 routes |
| migration | 21 tests pass against MySQL 8 + Postgres |

The database is 208 tables in 4 Alembic revisions, with `alembic check` clean. Every admin and portal menu item is implemented; none is marked "Coming soon".

## Modules

- **Platform:**
  - authentication: JWT access token plus a rotating httpOnly refresh cookie, Argon2 hashing (legacy bcrypt hashes are verified and upgraded), login throttling, password reset;
  - role-based permissions with 564 permission keys and no privilege escalation;
  - school settings and module toggles, academic years, audit log, login log;
  - validated file storage (local or S3);
  - email/SMS behind swappable providers, configurable in the database, with test-send;
  - background and scheduled jobs, and database backups.
- **Students and academics:**
  - students, families and siblings, enrollments, multi-class students;
  - CSV import and promotion;
  - public online admission with admin review;
  - custom fields, system fields, student profile self-service with approval;
  - classes, sections, subjects, subject groups, class teachers;
  - a timetable that detects clashes;
  - 11 student information reports.
- **Attendance and exams:**
  - daily and period attendance, holidays, an auto-absent job, a signed biometric device API, student leave, reports;
  - offline exams computed on the server: grading, ranking with ties, weighted linked exams, marksheet and admit-card PDFs;
  - online exams: a question bank, a timer enforced on the server, auto-grading, descriptive marking, ranks.
- **Homework, lesson plans and syllabus, download center, video tutorials.**
- **Fees and finance:**
  - fee structures with fine rules, discounts, invoices that keep the amounts from when they were assigned;
  - collection with row locking, receipt numbers with no gaps, reversals, carry-forward, bank slips, reminders;
  - Stripe/Razorpay/PayPal checkout, recorded only after server-side verification, never twice;
  - transport and hostel fees billed through fees;
  - income and expense, and finance reports.
- **HR:** staff, departments, staff attendance, leave, payroll and payslips (paying a payslip posts an expense), teacher ratings.
- **Operations:**
  - front office (enquiries that convert to admissions, visitors, calls, post, complaints);
  - library (copies, limits, fines);
  - inventory (stock as a ledger that can't go negative);
  - transport (routes, stops, vehicles, seat limits) and hostel (rooms, beds);
  - certificates and ID cards with gap-free serial numbers;
  - alumni and events, student CV;
  - calendar, annual calendar and holidays.
- **Communications:**
  - editable, escaped templates for 17 events and scheduled messages;
  - logs, notice board, in-app notifications;
  - chat that checks participants;
  - a dashboard of widgets filtered by permission.
- **Front CMS and public website** at `/`: pages, menus, news, events, gallery, banners, SEO and sitemap, and a contact form.
- **Student/parent portal:** dashboard, profile, attendance, leave, timetable, results, online exams, homework, lesson plans, downloads, fees and online payment, library, transport, hostel, calendar, notices, notifications, chat and teacher ratings. Students and parents can only reach their own records.
- **Data migration:** `plan / run / verify / report`, safe to re-run, with money checked against the legacy totals.

## Known limitations

- **Attendance and multi-class students:** a student in several classes still has one attendance record per day. The auto-absent job and the attendance reports cover only the primary class.
- **Data migration:** legacy uploaded files, transport and hostel data, and the phase-4 modules (library, homework, and so on) are not yet migrated from legacy.
- **PDFs need Pango** (in the Docker image). Without it, PDF endpoints return 503 or fall back to HTML.
- **Payment gateways** are tested only with mocked provider APIs. Test every gateway with sandbox keys before going live.

Details and the full request lists are in each [`docs/rewrite/modules/*.md`](../docs/rewrite/modules/).
