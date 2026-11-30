# Smart School rewrite: architecture and conventions

This spec is binding for every agent working on the rewrite. It is a rewrite of the legacy CodeIgniter app in `application/`. The behaviour reference is `docs/` (01–64), which you should read for your module. **Do not port the legacy bugs**: the security issues in `docs/fixes/*` and the per-module "quirks and risks" sections are all fixed by design here.

- `apps/backend/`: FastAPI (Python 3.12)
- `apps/frontend/`: Next.js (TypeScript)
- **The top-level `backend/` folder belongs to the legacy PHP app** (its CSS/JS/images). Never put new code there, and never modify it.
- The legacy PHP app stays untouched as a reference.

## 1. Repository layout

```
apps/backend/                     FastAPI service
  pyproject.toml             uv-managed; ruff + mypy + pytest config
  .env / .env.example        all runtime settings (see §6)
  alembic.ini, alembic/      migrations (ONLY the coordinator creates revisions; see §8)
  app/
    main.py                  app factory: create_app()
    core/                    config, db, security, deps, errors, logging, pagination, permissions, storage, audit
    integrations/            email/, sms/, payments/ (provider adapters behind interfaces)
    workers/                 background jobs (ARQ) + scheduled jobs (replaces cron)
    modules/<module>/        one package per business module (see §3)
    seeds/                   idempotent seeders (permissions, roles, superadmin, defaults)
  tests/                     mirrors app/modules; conftest provides db + client + auth fixtures
  Dockerfile
apps/frontend/                    Next.js app
  src/app/                   App Router route groups: (auth), (admin), (portal)
  src/components/ui/         shadcn/ui primitives
  src/components/            shared composites (DataTable, PageHeader, FormField, ConfirmDialog, …)
  src/features/<module>/     api.ts (typed client + TanStack Query hooks), schemas.ts (zod), components/
  src/lib/                   api client, auth, permissions, utils, env
  src/config/navigation.ts   sidebar definition (all modules, permission-gated)
docker-compose.yml           postgres, redis, mailpit, backend, worker, frontend
```

## 2. Backend stack

- **Runtime:** Python 3.12 and FastAPI, managed with **uv**.
- **Database:** SQLAlchemy 2.0 async (`asyncpg`) and Alembic, on PostgreSQL 17.
- **Validation and settings:** Pydantic v2 and pydantic-settings.
- **Auth:**
  - Passwords are hashed with Argon2 (`pwdlib[argon2]`).
  - JWTs use `pyjwt`: the access token lasts 15 minutes and is returned in the response body; the refresh token lasts 7 days and is set as an httpOnly, Secure, SameSite=Lax cookie on `/api/v1/auth`.
  - Refresh tokens rotate and are stored hashed in `refresh_tokens`, so they can be revoked.
  - Login is rate-limited (Redis).
- **Background jobs and scheduling:** ARQ (Redis). These replace the legacy cron controllers.
- **Email:** `aiosmtplib`, sent to Mailpit in dev.
- **SMS:** a provider interface, with a Twilio adapter plus a console adapter for dev.
- **Payments:** a `PaymentProvider` interface with Stripe, Razorpay and PayPal adapters.
  - Every confirmation is verified **server-side**: a webhook signature and/or an API lookup.
  - The amount comes from the server.
  - Recording is idempotent on `(provider, provider_payment_id)`.
- **Files:** a `Storage` interface with local and S3 backends.
  - Uploads are checked by extension, sniffed MIME type and size.
  - Stored files get random names.
  - Files are served through an authenticated endpoint or a signed URL, never by direct path.
- **PDF:** WeasyPrint with Jinja2 templates.
- **Tooling:** ruff (lint and format), mypy (strict on `app/core`), and pytest with `pytest-asyncio` and httpx `AsyncClient`.

## 3. Backend module layout (all modules the same)

```
app/modules/<module>/
  __init__.py
  models.py        SQLAlchemy models (import Base from app.core.db)
  schemas.py       Pydantic request/response models (XxxCreate, XxxUpdate, XxxRead, XxxListParams)
  repository.py    DB queries only (no HTTP, no business rules)
  service.py       business rules, transactions, permission-independent logic, raises domain errors
  router.py        APIRouter; thin: parse → check permission → call service → return schema
  deps.py          (optional) module-specific dependencies
```

Rules:
- **Routers are discovered automatically.** `app/main.py` includes `app.modules.<name>.router:router` for every module package. Do not edit `main.py` to register a router.
- **Models are discovered automatically.** `app/core/db_registry.py` imports every `app.modules.*.models`, so Alembic and tests see all tables.
- **Every endpoint declares its permission:**
  - With a permission key: `Depends(require_permission("student", "view"))`. The actions are `view`, `add`, `edit` and `delete`.
  - For portal endpoints: `Depends(require_portal_user())`, which covers students and parents.
  - The permission keys are defined **once**, in `app/core/permissions.py` (the catalog, seeded into the DB). Only the foundation owner adds keys. Module agents list missing keys in their report.
- **Ownership is checked in the service for every portal read.** A student sees only their own data; a parent sees only their linked children's.
- **Money is handled strictly:**
  - Use `Numeric(12, 2)` and Python `Decimal` everywhere.
  - Never trust client totals.
  - Payments go into rows in `fee_payments`, never into a JSON column.
- **Lists use shared pagination.** They use the `Page[T]` response (`items`, `total`, `page`, `size`) and the shared params `?page=&size=&sort=&q=`.
- **Errors use one shape.** They are raised as `AppError` subclasses (`NotFound`, `Conflict`, `PermissionDenied`, `ValidationFailed`) and mapped to `{"error": {"code", "message", "details"}}`.
- **The academic year is explicit.** Requests carry the academic year (`?academic_year_id=` or a header `X-Academic-Year`), falling back to the school's current year from settings. It is never stored per user session.
- **Deletes are safe:**
  - Business records use soft delete (`deleted_at`).
  - FKs use `ON DELETE RESTRICT` by default.
  - Services refuse to delete records that are referenced, and raise `Conflict` with a clear message.
- **Every mutation is audited.** It calls `audit.record(actor, action, entity, entity_id, changes)`.
- **Naming and columns:**
  - Tables are snake_case plural.
  - PKs are `id` BIGINT identity.
  - Every table has `created_at` and `updated_at` (timestamptz).
  - Use enums for statuses, never `'yes'/'no'` strings.
  - Use `utf8` text (Postgres default).
  - Add unique constraints for real invariants, for example one enrollment per student per academic year.

## 4. Frontend stack and conventions

- **Framework and UI:** Next.js 15 (App Router) with TypeScript `strict`, Tailwind CSS v4, and shadcn/ui on Radix. Icons come from lucide-react.
- **Data and forms:** TanStack Query for server state; react-hook-form with zod for forms; TanStack Table for data tables.
- **Package manager:** npm. **Only the foundation owner adds dependencies**; module agents list the ones they need in their report.
- **Auth:**
  - The access token is kept in memory only (a React context).
  - On a 401, the API client silently calls `/auth/refresh`, which uses the refresh cookie.
  - `middleware.ts` redirects to `/login` when there is no refresh cookie. This is a UX guard only; the backend enforces access.
- **Route groups:**
  - `(auth)`: login, forgot-password and reset-password pages.
  - `(admin)`: staff pages under `/admin/...`, with the sidebar from `src/config/navigation.ts` filtered by permission.
  - `(portal)`: student and parent pages under `/portal/...`. A parent can switch between their children.
- **Per-feature code:**
  - `src/features/<module>/api.ts` exports typed fetchers and query/mutation hooks.
  - `schemas.ts` holds the zod schemas that mirror the backend Pydantic schemas.
  - Pages under `src/app` are thin and compose feature components.
- **Permission-aware UI** comes from `usePermission(key, action)` and `<Can perm="student:add">`. Hiding things in the UI is cosmetic; the backend is the source of truth.
- **Every data view has four states:** loading skeletons, an empty state, an error state, and toast feedback on mutations.
- **i18n** uses next-intl, with messages in `src/messages/en.json`. Each module adds its own namespace. RTL has to work: use logical CSS properties.
- **Accessibility:** use labels, keyboard navigation and focus management, and prefer shadcn primitives.

## 5. API conventions

- **Paths:**
  - The base path is `/api/v1`.
  - Resources are nouns and plural, e.g. `/students`, `/students/{id}`, `/students/{id}/enrollments`.
  - Actions that aren't CRUD are sub-resources: `POST /enrollments/promote`, `POST /fee-invoices/{id}/payments`.
  - Portal endpoints live under `/api/v1/portal/...`.
- **JSON:** field names are `snake_case`. The frontend keeps snake_case in its types, with no conversion layer.
- **Values:** dates are ISO 8601, and money is a string decimal (`"1250.00"`).
- **Docs:** OpenAPI is served at `/api/docs`. Every route has a `summary`, `response_model` and tags.

## 6. Configuration

All settings live in `apps/backend/.env`, read through `app/core/config.py` (`Settings`, pydantic-settings). No secrets appear in code. `apps/backend/.env.example` holds the same keys with placeholder values. Both `.env` and `apps/frontend/.env.local` are git-ignored. The frontend's only setting is `NEXT_PUBLIC_API_URL`.

## 7. Foundation (Phase 1) vs modules (Phase 2)

**The foundation owns** these shared models (in `app/modules/core_*` or `app/core`):
- `users`, `roles`, `permissions`, `role_permissions`, `refresh_tokens`, `password_reset_tokens`
- `audit_logs`, `school_settings`
- `academic_years`, `classes`, `sections`, `class_sections`, `subjects`
- `students`, `guardians`, `student_guardians`, `enrollments` (student × academic_year × class_section, with roll_no)
- `staff`, `departments`, `designations`
- `files`

Module agents may **add columns** to the shared models only by listing the change in their report. They create their own tables in their own module.

**Phase 1 modules:**

| Module package | Owner | Scope |
|---|---|---|
| `auth`, `users`, `roles`, `settings`, `academic_years`, `audit`, `files` | foundation | login/refresh/logout/reset, RBAC admin, school settings, academic years, audit log viewer, file upload/download |
| `students`, `admissions`, `academics` | students agent | students/guardians/enrollments CRUD, CSV import, promotion, categories, houses, online admission (no payment); classes/sections/subjects/subject groups/class teachers/timetable CRUD |
| `attendance`, `exams` | attendance-exams agent | daily and period student attendance, student leave, attendance reports; exam groups, exams, schedules, marks entry, grading scales, results, rank, marksheet PDF, admit cards |
| `fees`, `payments`, `finance` | fees agent | fee types/groups/structures, assignment, discounts, fines, invoices, collection, receipts PDF, carry-forward, offline payments approval, Stripe/Razorpay/PayPal with webhooks, income/expense, finance reports |
| `hr` | hr agent | staff CRUD and documents, departments, designations, staff attendance, leave types/requests/approval, payroll and payslips PDF |
| `communications`, `dashboard` | platform agent | email/SMS templates and sending (jobs), notice board, notifications, scheduled reminders (fees due, events), admin dashboard widgets |

**Phase 3:** the student/parent portal, the legacy MySQL → Postgres data-migration script, and integration.

**Later phases:** library, inventory, transport, hostel, front office, front CMS/public site, chat, homework, lesson plans/syllabus, online exams, certificates/ID cards, alumni, download center, calendar.

## 8. Migrations and tests

- **Only the coordinator creates Alembic revisions.** The foundation creates the initial revision for the foundation tables. Module agents **must not** add Alembic revisions; tests build their schema with `Base.metadata.create_all`.
- **Tests run against a real Postgres.** Dev and test Postgres is `postgresql+asyncpg://smartschool:smartschool_dev@localhost:55439/<db>`. Each agent uses its own test database, named `test_<agent>`, set through the `TEST_DATABASE_URL` environment variable.
- **Before finishing, each agent runs these, and they must pass:**
  - `uv run ruff check`
  - `uv run ruff format --check`
  - `uv run pytest tests/modules/<its modules>`
  - on the frontend, `npm run lint` and `npm run typecheck`
- **Tests to write** for every endpoint: the happy path, permission denied, validation, and (for portal endpoints) ownership.

## 9. Parallel-work rules

- **Edit only your module's folders:** `apps/backend/app/modules/<yours>/`, `apps/backend/tests/modules/<yours>/`, `apps/frontend/src/features/<yours>/`, and `apps/frontend/src/app/(admin)/admin/<yours>/`. Also add your namespace to `apps/frontend/src/messages/en.json`, re-reading the file before editing it.
- **Do not edit core or shared files.** Anything you need changed there goes in your report under "Requests for foundation".
- **Write a report** in `docs/rewrite/modules/<module>.md` covering: endpoints, tables, business rules, what was ported vs deliberately changed from legacy, what's missing, and requests.
