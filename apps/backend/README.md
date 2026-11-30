# Smart School backend (FastAPI)

The API for the Smart School rewrite. The binding spec is [`docs/rewrite/ARCHITECTURE.md`](../../docs/rewrite/ARCHITECTURE.md); this file covers how to run the backend and how to add a module.

## Setup

Requirements: [uv](https://docs.astral.sh/uv/), Docker (for Postgres/Redis/Mailpit), and optionally `brew install pango` to render PDFs locally.

```bash
cd apps/backend
uv python install 3.12          # pinned in .python-version
uv sync                         # creates .venv with runtime + dev dependencies
cp .env.example .env            # then fill in secrets (see below); a working dev .env exists already

# infrastructure (from the repo root), or use your own Postgres 17 / Redis 7
(cd ../.. && docker compose up -d postgres redis mailpit)

uv run alembic upgrade head     # create tables
uv run python -m app.seeds      # permissions, system roles, superadmin, settings, current year
```

Generate secrets with `uv run python -c "import secrets; print(secrets.token_urlsafe(48))"`. The first superadmin is created from `FIRST_SUPERADMIN_USERNAME` / `_EMAIL` / `_PASSWORD` in `.env`; the seeder never overwrites an existing user's password.

## Commands

| Task | Command |
|---|---|
| API (reload) | `uv run uvicorn --factory app.main:create_app --reload --port 8000` |
| Worker (jobs + cron) | `uv run arq app.workers.worker.WorkerSettings` |
| Migrate | `uv run alembic upgrade head` |
| Seed (idempotent) | `uv run python -m app.seeds` |
| Tests | `uv run pytest` (`TEST_DATABASE_URL` selects the DB; see [tests/README.md](tests/README.md)) |
| Coverage | `uv run pytest --cov=app --cov-report=term-missing` |
| Lint / format | `uv run ruff check` · `uv run ruff format` (`--check` in CI) |
| Types | `uv run mypy app/core` (strict) · `uv run mypy app` |
| New migration (**coordinator only**) | `uv run alembic revision --autogenerate -m "..."`, then review it |

URLs in dev: API `http://localhost:8000/api/v1`, OpenAPI UI `http://localhost:8000/api/docs`, health `http://localhost:8000/api/health`, Mailpit `http://localhost:8025`.

`docker compose up -d --build` (repo root) runs the whole stack: postgres, redis, mailpit, `migrate` (migrations + seeds, one-shot), backend, worker and frontend. Compose reads `apps/backend/.env` and overrides the hostnames (`postgres`, `redis`, `mailpit`) itself; ports are listed at the top of `docker-compose.yml`.

## Configuration

Every setting is an environment variable read by `app/core/config.py` (`Settings`) from `apps/backend/.env`. `.env.example` lists every key, grouped and commented: app, security/JWT, database, Redis/jobs, CORS/frontend, cookies, SMTP, SMS, storage (local/S3), payments (Stripe/Razorpay/PayPal + webhook secrets, `PAYMENT_MODE`), rate limits, first superadmin, logging and locale defaults. With `APP_ENV=production` the app refuses to start with short secrets, `COOKIE_SECURE=false` or `DEBUG=true`.

## Layout

```
app/
  main.py                create_app(): middleware, error handlers, router auto-discovery, /api/health
  core/
    config.py            Settings
    db.py                engine/session, Base (+ naming convention), IdMixin, TimestampMixin,
                         SoftDeleteMixin, str_enum(), delete_or_conflict()
    db_registry.py       imports every app.modules.*.models (Alembic + tests use it)
    deps.py              get_db/DbSession, get_current_user, require_permission, require_any_permission,
                         require_superadmin, require_staff_user, require_portal_user, get_academic_year
    ownership.py         accessible_student_ids / ensure_student_access (portal ownership)
    permissions.py       THE permission catalog + portal feature list
    errors.py            AppError hierarchy + handlers -> {"error": {code, message, details}}
    pagination.py        Page[T], page_params (page/size/sort/q), apply_sort (whitelist), paginate
    security.py          Argon2, JWT, opaque token hashing, HMAC signing, password policy
    storage.py           Storage protocol, LocalStorage, S3Storage, upload validation
    audit.py             record(), snapshot(), diff()
    rate_limit.py        Redis sliding window (fails open if Redis is down)
    logging.py           structlog config + request-id middleware
    middleware.py        security headers
    pdf.py               render_pdf(template, context) with WeasyPrint
    schemas.py           ORMModel, InputModel (extra=forbid), MessageResponse
  integrations/
    email/               EmailSender (SMTP via aiosmtplib, console), Jinja2 templates
    sms/                 SmsSender (Twilio via httpx, console)
    payments/            PaymentProvider + Stripe, Razorpay, PayPal adapters
  workers/               ARQ WorkerSettings, core jobs (send_email, send_sms), module job discovery, queue
  modules/
    auth users roles settings academic_years audit files      foundation feature modules
    core_academics core_students core_staff                    shared models + minimal read schemas
  seeds/                 python -m app.seeds
alembic/                 async env.py; versions/ (coordinator only)
tests/                   conftest.py, factories.py, README.md
```

## Writing a module (step by step)

Example: a tiny `library` module with a `books` table.

1. **Package**: create `app/modules/library/` with `__init__.py`, `models.py`, `schemas.py`, `repository.py`, `service.py`, `router.py`. Nothing needs registering: models are picked up by `db_registry` and `router` by `main.py`.

2. **Model** (`models.py`): import `Base` and the mixins; use `BigInteger` FKs with `ondelete="RESTRICT"`, `Numeric(12, 2)` for money, and `str_enum()` for statuses.
   ```python
   from sqlalchemy import BigInteger, ForeignKey, String
   from sqlalchemy.orm import Mapped, mapped_column
   from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin

   class Book(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
       __tablename__ = "books"
       title: Mapped[str] = mapped_column(String(200))
       isbn: Mapped[str | None] = mapped_column(String(20), unique=True)
       cover_file_id: Mapped[int | None] = mapped_column(
           BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))
   ```

3. **Schemas** (`schemas.py`): `BookCreate(InputModel)`, `BookUpdate(InputModel)` (all optional), `BookRead(ORMModel)`. Money fields are `Decimal` (they serialize as strings).

4. **Repository** (`repository.py`): queries only. Filter `deleted_at IS NULL`, and escape search input with `like_pattern()`.
   ```python
   def list_stmt(search: str | None) -> Select[Any]:
       stmt = select(Book).where(Book.deleted_at.is_(None))
       if search:
           stmt = stmt.where(Book.title.ilike(like_pattern(search), escape="\\"))
       return stmt
   ```

5. **Service** (`service.py`): business rules, audit, commit. Raise `NotFound`, `Conflict`, `ValidationFailed` or `PermissionDenied`.
   ```python
   SORTABLE = {"title": Book.title, "created_at": Book.created_at}

   async def list_books(db, params: PageParams) -> Page[BookRead]:
       stmt = apply_sort(repo.list_stmt(params.search), params.sort, SORTABLE, [Book.id])
       rows, total = await paginate(db, stmt, params)
       return Page[BookRead](items=[BookRead.model_validate(r) for r in rows],
                             total=total, page=params.page, size=params.size)

   async def create_book(db, actor: CurrentUser, data: BookCreate) -> BookRead:
       book = Book(**data.model_dump())
       db.add(book)
       await db.flush()
       await audit.record(db, actor, "create", "book", book.id, data.model_dump())
       await db.commit()
       return BookRead.model_validate(book)
   ```

6. **Router** (`router.py`): thin. Every endpoint declares its permission, `summary`, `response_model` and tags.
   ```python
   router = APIRouter(prefix="/books", tags=["library"])
   CanView = Annotated[CurrentUser, Depends(require_permission("book", "view"))]
   CanAdd = Annotated[CurrentUser, Depends(require_permission("book", "add"))]

   @router.get("", response_model=Page[BookRead], summary="List books")
   async def list_books(db: DbSession, _: CanView,
                        params: Annotated[PageParams, Depends(page_params)]) -> Page[BookRead]:
       return await service.list_books(db, params)

   @router.post("", response_model=BookRead, status_code=201, summary="Add a book")
   async def create_book(db: DbSession, actor: CanAdd, body: BookCreate) -> BookRead:
       return await service.create_book(db, actor, body)
   ```
   `require_permission` raises at import time if the key is not in the catalog, so typos fail fast.

7. **Tests**: add `tests/modules/library/` (with `__init__.py`). See [tests/README.md](tests/README.md).

Other building blocks:
- **Academic year**: `year: AcademicYearDep` resolves `?academic_year_id=` or the `X-Academic-Year` header, falling back to the school's current year.
- **Portal endpoints**: `Depends(require_portal_user())`, then in the service `await ensure_student_access(db, current, student_id)` or filter by `await accessible_student_ids(db, current)`.
- **Uploads**: `await files.service.save_upload(db, storage, actor, upload, kind=FileKind.IMAGE, category="book_cover")` (validates extension + sniffed content + size and stores under a random name), then hand out `files.service.signed_url(file_id)`.
- **Deletes**: soft delete (`obj.soft_delete()`), or `await delete_or_conflict(db, obj, "In use by ...")` for hard deletes blocked by RESTRICT FKs.
- **Module toggles**: `await settings.service.is_module_enabled(db, "library")`.
- **Notifications to people** (fee receipts, absences, results...): use `notify()` from the communications module (next section). Admins edit those templates and toggle channels in the UI, and every message is logged.
- **Fixed system emails** (not admin-editable): `await queue.enqueue("send_email", to=[...], template="my_template", context={...})` with `queue: JobQueue = Depends(get_queue)`. Put templates in `app/modules/<module>/templates/email/<name>.subject.txt|.txt|.html`.
- **Background / scheduled jobs**: add `app/modules/<module>/jobs.py` with `FUNCTIONS = [...]` and `CRON_JOBS = [cron(fn, hour={7}, minute={0})]`. The worker discovers both. Jobs take `ctx` first, must be idempotent, and open their own session with `get_sessionmaker()`.
- **PDFs**: `await render_pdf("library/label.html", ctx)` with templates in `app/modules/<module>/templates/pdf/` (extend `base.html`).
- **Payments**: `get_payment_provider("stripe")`. Build `CheckoutOrder` from server-side amounts, confirm with `verify_callback` / `parse_webhook`, compare amount/currency/reference to your record, and store idempotently on `(provider, provider_payment_id)`.

## Messaging API for modules: `notify()`

`app.modules.communications.notify.notify` sends an **event** to people by email, SMS and/or in-app notification. It renders the event's templates, which admins can edit, writes one `message_logs` row per recipient and channel, and hands delivery to the `deliver_messages` ARQ job.

```python
async def notify(
    db: AsyncSession,
    event_key: str,                          # a key from communications/events.py
    recipients: Sequence[Recipient],
    context: dict[str, Any],                 # the event's template variables
    channels: Iterable[str | Channel] | None = None,   # "email" | "sms" | "in_app"; None = all
    *,
    queue: JobQueue | None = None,           # the request's queue (Depends(get_queue)); None = default
    dedupe_key: str | None = None,           # idempotency: same key -> not sent twice per recipient+channel
    link: str | None = None,                 # in-app notification target (a path such as "/portal/fees")
    actor_id: int | None = None,
    force: bool = False,                     # ignore the Notification Settings toggles (explicit admin actions)
) -> NotifyResult                            # batch_id, queued, skipped, failed, in_app, duplicates, channels
```

```python
from app.modules.communications.notify import notify
from app.modules.communications.recipients import student_recipients

recipients = await student_recipients(db, [student.id])            # the student and their guardians
await notify(db, "fee_payment_received", recipients,
             {"amount": "500.00", "currency": "USD", "receipt_no": receipt.number,
              "paid_on": payment.paid_on.isoformat()},
             queue=queue, dedupe_key=f"fee_payment:{payment.id}", link="/portal/fees")
```

- **Recipients** come from `app.modules.communications.recipients`:
  - `student_recipients(db, ids, students=True, guardians=True)`
  - `guardian_recipients`, `staff_recipients`, `user_recipients`, `role_recipients`
  - or `Recipient(type=RecipientType.ADDRESS, email=..., phone=...)` for a raw address.

  Contact details are read when you call the helper. Guardian entries carry `student_name` in their per-recipient context, and every template also gets `school_name` and `recipient_name`.
- **Events** are listed in `app/modules/communications/events.py`: `student_admission`, `login_credential`, `fee_due_reminder`, `fee_payment_received`, `exam_result_published`, `absent_student`, `leave_status`, `password_reset`, `homework_assigned`, `notice_published` and `birthday`. Each event declares its variables with sample data (used for the live preview and to validate templates) and its default channels. Unknown keys raise `LookupError`. To add an event, ask the platform owner.
- **Settings are respected.** Only the channels enabled in Notification Settings are used, and only the recipient kinds switched on for the event (student, guardian, staff), unless you pass `force=True`.
- **`notify()` commits the session** (the worker has to see the queued rows), so call it after your own changes are ready. It never raises for delivery problems:
  - a recipient with no address is logged as `skipped`;
  - a template error is logged as `failed`;
  - an SMTP or SMS provider error marks the log `failed`, and an admin can resend it from the Email/SMS log.
- **Business hooks use `notify_safely()`** (same signature; `recipients` may also be a zero-argument async callable). Call it **after your own `commit()`** (ideally after building the response): recipient resolution, rendering and the log writes run inside a SAVEPOINT, so any failure is logged (`notify_failed`) and rolled back to that savepoint without touching the caller's committed, still-loaded objects; it returns `None` instead of raising. Wrap a module hook that also reads data in `@notification_hook("<module>.<event>")` and do those reads inside `async with db.begin_nested():`. Wired events: `student_admission` + `login_credential` (students/admissions; credentials are a set-password link), `absent_student` (attendance sheet for today + auto-absent, one per student per day), `leave_status` (student and staff leave decisions), `exam_result_published` (first publish; once per exam and student), `fee_payment_received` (counter, offline approval, online), `fee_due_reminder` (reminder job).
- **Delivery depends on the queue.** With `TASK_QUEUE_BACKEND=inline` (tests) messages are delivered right away in the caller's session, so `email_outbox` and `sms_outbox` contain them after the call. With ARQ, the `dispatch_scheduled_messages` cron (every minute) re-dispatches logs stuck in `queued` for more than 10 minutes.
- **Rendering is safe.** It uses a sandboxed Jinja2 environment; HTML email autoescapes variables and is sanitised with an allowlist. A missing variable renders as an empty string.

## Dashboard widgets: the registry

`GET /api/v1/dashboard/widgets` returns only the widgets the user holds `<widget_key>:view` for, where the key is a `dashboard_and_widgets` resource in `permissions.py`, and only when the widget's module is enabled. A module contributes a widget by adding `app/modules/<module>/widgets.py`. It is imported automatically:

```python
from app.modules.dashboard.registry import WidgetContext, register_widget

@register_widget("monthly_fees_collection_widget", title="Fees collected this month",
                 kind="stat", module="fees_collection", order=30)          # kind: stat|bar|donut|list
async def monthly_fees(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any] | None:
    # ctx.user (CurrentUser), ctx.academic_year (AcademicYear), ctx.today (the school's local date)
    return {"value": "12500.00", "format": "money"}                         # None = hide the widget
```

- **Data shapes:**
  - `stat`: `{"value", "format": "number"|"money"|"percent", "hint"?, "hint_value"?}`
  - `bar` / `donut`: `{"series": [{"label", "value"}], "value"?: total, "format"?}`
  - `list`: `{"items": [{"label", "value", "href"?}]}`
- **Failures stay contained.** A provider that raises is isolated (it runs in a SAVEPOINT) and the widget is returned with `error` set.
- **Keys are checked at import.** Registering a key that is not a `dashboard_and_widgets` resource raises at import time.
- **Built-in widgets** (shared models): `student_count_widget`, `student_head_count_widget` (students by class) and `staff_role_count_widget`. Module widgets: `fees/widgets.py` (`monthly_fees_collection_widget`, `fees_awaiting_payment_widget`, `fees_overview_widget`), `finance/widgets.py` (`monthly_expense_widget`, `income_donut_graph`, `expense_donut_graph`, `fees_collection_expense_monthly_chart`, `fees_collection_expense_yearly_chart`), `attendance/widgets.py` (`today_attendance_widget`, `student_present_today_widget`, `student_approved_leave_widget`) and `hr/widgets.py` (`staff_present_today_widget`, `staff_approved_leave_widget`). Helpers for timezone-correct bounds are in `dashboard/helpers.py`.
- **Grouped bars** (e.g. fees vs expenses): `{"series": [{"label", "value", "values": {"fees": n, "expense": n}}], "keys": ["fees", "expense"], "totals": {...}, "format"}`. Series labels that match `dashboard.series.<label>` in the frontend messages are translated.

## Permission catalog

`app/core/permissions.py` is the single source of truth. A permission is `"<resource>:<action>"` with action in `view|add|edit|delete`; only the actions listed for a resource exist. `python -m app.seeds` syncs the `permissions` table (adds new keys, drops removed ones). Superadmins (`roles.is_superadmin`, never the role *name*) pass every check. The frontend receives the effective list in `GET /auth/me` as `permissions`. **Only the foundation owner edits the catalog**; module agents list missing keys in their report.

Resources by module (V/A/E/D = view/add/edit/delete). Core modules cannot be disabled.

- **system_settings** (core): `general_setting` VE, `academic_year` VAED, `role` VAED, `user_account` VAED, `module_setting` VE, `notification_setting` VE, `sms_setting` VE, `email_setting` VE, `payment_method` VE, `front_cms_setting` VE, `print_header_footer` VE, `language` VAED, `language_switcher` V, `currency` VE, `currency_switcher` V, `custom_field` VAED, `system_field` VE, `student_profile_update` VE, `backup` VAD, `restore` V, `file` VAD, `audit_log` V, `user_log` V
- **student_information** (core): `student` VAED, `student_import` VA, `student_category` VAED, `student_house` VAED, `disable_student` VE, `disable_reason` VAED, `student_timeline` VAED
- **academics** (core): `class` VAED, `section` VAED, `subject` VAED, `subject_group` VAED, `class_teacher` VAED, `class_timetable` VE, `teacher_timetable` V, `promote_student` VE
- **multi_class**: `multi_class_student` VAED
- **online_admission**: `online_admission` VED
- **student_attendance**: `student_attendance` VAE, `attendance_by_date` V, `student_leave` VAED
- **examination**: `exam_group` VAED, `exam` VAED, `exam_subject` VE, `exam_schedule` V, `exam_student` VE, `exam_marks` VE, `marks_import` VA, `marks_grade` VAED, `marks_division` VAED, `exam_publish` VE, `link_exam` VE, `generate_rank` VE, `exam_result` V, `design_admit_card` VAED, `print_admit_card` V, `design_marksheet` VAED, `print_marksheet` V
- **fees_collection**: `collect_fees` VAD, `fees_type` VAED, `fees_group` VAED, `fees_master` VAED, `fees_group_assign` VE, `fees_discount` VAED, `fees_discount_assign` VE, `fees_carry_forward` VE, `fees_reminder` VE, `search_fees_payment` V, `search_due_fees` V, `offline_bank_payment` VE
- **income**: `income` VAED, `income_head` VAED, `search_income` V
- **expense**: `expense` VAED, `expense_head` VAED, `search_expense` V
- **human_resource** (core): `staff` VAED, `disable_staff` VE, `staff_profile_other` V, `staff_timeline` VAED, `department` VAED, `designation` VAED, `staff_attendance` VAE, `leave_type` VAED, `staff_leave_request` VA, `staff_leave_approval` VED, `staff_payroll` VAED, `teacher_rating` VED
- **communicate**: `notice_board` VAED, `email` VA, `sms` VA, `email_template` VAED, `sms_template` VAED, `email_sms_log` V, `schedule_email_sms_log` VE, `login_credentials_send` VA
- **dashboard_and_widgets** (core): `academic_year_switch` V, `fees_collection_expense_monthly_chart` V, `fees_collection_expense_yearly_chart` V, `monthly_fees_collection_widget` V, `monthly_expense_widget` V, `student_count_widget` V, `staff_role_count_widget` V, `fees_awaiting_payment_widget` V, `converted_leads_widget` V, `fees_overview_widget` V, `enquiry_overview_widget` V, `library_overview_widget` V, `today_attendance_widget` V, `income_donut_graph` V, `expense_donut_graph` V, `staff_present_today_widget` V, `student_present_today_widget` V, `student_head_count_widget` V, `staff_approved_leave_widget` V, `student_approved_leave_widget` V
- **reports** (core): `student_report`, `guardian_report`, `student_history`, `student_login_credential_report`, `class_subject_report`, `admission_report`, `sibling_report`, `student_profile`, `student_gender_ratio_report`, `student_teacher_ratio_report`, `online_admission_report`, `homework_evaluation_report`, `fees_statement`, `balance_fees_report`, `balance_fees_report_with_remark`, `balance_fees_statement`, `fees_collection_report`, `online_fees_collection_report`, `daily_collection_report`, `income_report`, `income_group_report`, `expense_report`, `expense_group_report`, `payroll_report`, `attendance_report`, `student_attendance_type_report`, `student_period_attendance_report`, `daily_attendance_report`, `biometric_attendance_log`, `staff_attendance_report`, `staff_report`, `exam_marks_report`, `rank_report`, `online_exam_wise_report`, `online_exams_report`, `online_exams_attempt_report`, `online_exams_rank_report`, `syllabus_status_report`, `teacher_syllabus_status_report`, `transport_report`, `hostel_report`, `book_issue_report`, `book_due_report`, `book_inventory_report`, `book_issue_return_report`, `stock_report`, `add_item_report`, `issue_item_report`, `alumni_report` (all V)
- **download_center**: `content` VAD, `content_type` VAED, `content_share` VD, `video_tutorial` VAED
- **library**: `book` VAED, `book_import` VA, `book_issue_return` VAE, `library_member_student` VAD, `library_member_staff` VAD
- **inventory**: `item_category`, `item`, `item_store`, `item_supplier`, `item_stock`, `issue_item` (all VAED)
- **transport**: `route` VAED, `vehicle` VAED, `assign_vehicle` VAED, `pickup_point` VAED, `route_pickup_point` VAED, `transport_fees_master` VE, `student_transport_fees` VAE
- **hostel**: `hostel` VAED, `room_type` VAED, `hostel_room` VAED
- **front_cms**: `cms_menu` VAED, `cms_page` VAED, `cms_event` VAED, `cms_gallery` VAED, `cms_news` VAED, `cms_media` VAD, `cms_banner` VAD
- **front_office**: `admission_enquiry` VAED, `admission_enquiry_follow_up` VAD, `visitor_book` VAED, `phone_call_log` VAED, `postal_dispatch` VAED, `postal_receive` VAED, `complaint` VAED, `front_office_setup` VAED
- **homework**: `homework` VAED, `homework_evaluation` VA, `daily_assignment` VE
- **lesson_plan**: `lesson` VAED, `topic` VAED, `lesson_plan` VAE, `syllabus_status` VE, `lesson_plan_comment` VAD, `copy_old_lesson` VA
- **online_examination**: `online_exam` VAED, `question_bank` VAED, `question_import` VA, `online_exam_question` VE, `online_exam_student` VE
- **certificate**: `student_certificate` VAED, `generate_certificate` V, `student_id_card` VAED, `generate_id_card` V, `staff_id_card` VAED, `generate_staff_id_card` V
- **calendar_to_do_list**: `calendar_todo` VAED
- **annual_calendar**: `annual_calendar` VAED, `holiday_type` VAED
- **alumni**: `alumni` VAED, `alumni_event` VAED
- **chat**: `chat` V
- **student_cv**: `cv_download` V, `cv_build` VAD, `cv_setting` VE

Portal feature toggles (`PORTAL_FEATURES`, stored per panel in school settings): `fees`, `class_timetable`, `homework`, `download_center`, `attendance`, `examinations`, `notice_board`, `library`, `transport_routes`, `hostel_rooms`, `calendar_to_do_list`, `online_examination`, `teachers_rating`, `chat`, `multi_class`, `lesson_plan`, `syllabus_status`, `apply_leave`, `visitor_book`, `student_timeline`.

Each resource keeps its legacy `short_code` in `ResourceDef.legacy` for the data migration. Besides the renames, some legacy action sets were corrected so that every mutation has a matching action:
- **gained `add`**: `student_import`, `marks_import`, `book_import`, `question_import`, `copy_old_lesson`, `email`, `sms`, `login_credentials_send`, `library_member_student`/`_staff` (also `delete`), `custom_field` (VAED), `cms_menu` (also `edit`);
- **gained `edit`**: `disable_student`, `disable_staff`, `promote_student`, `fees_group_assign`, `fees_discount_assign`, `fees_carry_forward`, `exam_publish`, `generate_rank`, `offline_bank_payment`, `print_header_footer`, `system_field`, `student_profile_update`, `currency`, `daily_assignment`, `cv_setting`, `book_issue_return` (also `add`), `staff_payroll`;
- `language` gained `view` and `edit`;
- **new keys** with no legacy row: `role`, `module_setting` (both were the Super Admin-only pseudo-category), `user_account` (was `user_status`), `file` (was `file_types`), `audit_log` (was the `audit_trail_report` report);
- **dropped**: `sidebar_menu` (navigation is code in the frontend now).

## Auth contract (implemented for the frontend)

- `POST /api/v1/auth/login` `{username, password}` (username or email, case-insensitive) → `TokenResponse` and sets the `refresh_token` cookie (httpOnly, SameSite=Lax, `Secure` per `COOKIE_SECURE`, `Path=/api/v1/auth`, 7 days).
- `POST /auth/refresh` (cookie) → `TokenResponse`, rotates the cookie. A rotated token replayed after a 10-second grace window revokes the whole session family.
- `POST /auth/logout` → 204; revokes the session and clears the cookie.
- `GET /auth/me` → `MeRead`.
- `POST /auth/password/forgot` `{email_or_username}` → always 202 `{message}`; emails a single-use link `FRONTEND_URL/reset-password?token=...` (valid 60 minutes).
- `POST /auth/password/reset` `{token, new_password}` → 200 `{message}`; invalid, used or expired tokens give 422 `invalid_reset_token`.
- `POST /auth/password/change` `{current_password, new_password}` → `TokenResponse` plus a new cookie; other sessions are revoked. A wrong current password gives **422** `invalid_password` (not 401, so the client doesn't try a refresh).

```
TokenResponse = {access_token, token_type: "bearer", expires_in: 900, user: MeRead}
MeRead = {
  id, username, email|null, full_name,
  user_type: "staff"|"student"|"parent",
  role: {id, name, is_superadmin} | null,        # null for students/parents
  permissions: ["resource:action", ...],         # superadmin: every key; portal users: []
  children: [{student_id, full_name, class_section_label|null, enrollment_id|null}],  # parents
  student_id: int|null,                          # students
  staff_id: int|null,                            # staff accounts linked to a staff record
  academic_year: {id, name} | null,              # school's current year
  must_change_password: bool
}
```

Error codes you will see: `invalid_credentials` (401), `rate_limited` (429 with `Retry-After`; 5 failures per username+IP give a 15-minute lock), `account_disabled` / `portal_disabled` (403, only after a correct password), `invalid_token` (401 on protected routes), `invalid_refresh_token` (401), `weak_password` (422).

## Conventions (summary)

- Async everywhere; routers are thin (parse → permission → service → schema); services hold the rules and `commit()`.
- Errors are `AppError` subclasses and render as `{"error": {"code", "message", "details"}}`. Request validation errors use `code: "validation_error"` with `details: [{loc, msg, type}]`.
- Lists return `Page[T]` (`items, total, page, size, pages`) and take `?page=&size=&sort=&q=`. Sort keys are whitelisted, and `-` means descending.
- Tables are snake_case plural with BIGINT identity `id`, `created_at`/`updated_at` (timestamptz), soft delete via `deleted_at`, FKs `ON DELETE RESTRICT` (token, association and audit tables are the documented exceptions), enums as VARCHAR + CHECK (`str_enum`), and a constraint naming convention.
- Money is `Numeric(12, 2)` / `Decimal`, serialized as strings.
- Every mutation calls `audit.record(...)`. Sensitive keys (`password`, `token`, `secret`, ...) are redacted.
- Log with `structlog.get_logger(__name__)`. Every line carries `request_id` (echoed in `X-Request-ID`).
- No secrets in code; all configuration comes from `.env`.

### Notes for the migration owner
- Enum CHECK constraints: `alembic/env.py` has a `render_item` hook that works around Alembic rendering them twice with SQLAlchemy 2.1. Keep it.
- `files.uploaded_by_id → users.id` uses `use_alter=True` (FK cycle users → staff/students → files → users). Autogenerate puts it inside `create_table`, where Alembic silently skips it, so the initial revision adds it with `op.create_foreign_key` at the end. Do the same for any future FK that closes a cycle.
