# Communications and dashboard (platform agent)

This covers the backend packages `app/modules/communications` and `app/modules/dashboard`, the frontend features `features/communications` and `features/dashboard`, and the foundation follow-ups F1–F5.

The functional reference is `docs/51` (communications), `docs/44` (notice board and notifications) and `docs/60` (dashboard).

## Endpoints (all under `/api/v1`)

### Events, templates and notification settings

| Method and path | Permission | Purpose |
|---|---|---|
| `GET /communications/events` | `notification_setting:view` or `email_template:view` or `sms_template:view` | Event registry: variables, sample data, audiences and effective settings |
| `PUT /communications/events/{key}/settings` | `notification_setting:edit` | Channel toggles (email, sms, in_app) and recipient flags (student, guardian, staff). Audited |
| `GET /communications/templates/events?channel=` | `{channel}_template:view` | The event templates of one channel, with defaults included |
| `GET /communications/templates/events/{key}/{channel}` | `{channel}_template:view` | One event template |
| `PUT /communications/templates/events/{key}/{channel}` | `{channel}_template:edit` | Customise an event template. Variables are validated. Audited |
| `DELETE /communications/templates/events/{key}/{channel}` | `{channel}_template:edit` | Reset the template to its default. Audited |
| `GET /communications/templates?channel=` | `{channel}_template:view`, or `email:add` / `sms:add` (composers) | Custom templates (`Page`) |
| `POST /communications/templates` | `{channel}_template:add` | Create a custom template |
| `GET /communications/templates/{id}` | `{channel}_template:view` | Get a custom template |
| `PATCH /communications/templates/{id}` | `{channel}_template:edit` | Update a custom template |
| `DELETE /communications/templates/{id}` | `{channel}_template:delete` | Delete a custom template (soft delete) |
| `POST /communications/templates/preview` | any template view | Render with the event's sample data. Returns subject, sanitised HTML, text, character count and SMS segments |

### Audience and composing messages

| Method and path | Permission | Purpose |
|---|---|---|
| `GET /communications/audience/class-sections` | `email:view` or `sms:view` | Audience builder options |
| `GET /communications/audience/roles` | `email:view` / `sms:view` / `notice_board:view,add,edit` | Role options |
| `GET /communications/audience/search?q=` | `email:view` or `sms:view` | Search students, guardians and staff |
| `POST /communications/audience/preview` | `email:view` or `sms:view` | Recipient count and a sample |
| `POST /communications/messages` | `email:add` and/or `sms:add`, for each chosen channel | Send now, or schedule when `send_at` is in the future. Audited |

### Scheduled messages and logs

| Method and path | Permission | Purpose |
|---|---|---|
| `GET /communications/scheduled` | `schedule_email_sms_log:view` | Scheduled messages (`?status=`) |
| `GET /communications/scheduled/{id}` | `schedule_email_sms_log:view` | One scheduled message |
| `PATCH /communications/scheduled/{id}` | `schedule_email_sms_log:edit` and the channel `:add` | Edit a message that is still `scheduled`. Audited |
| `POST /communications/scheduled/{id}/cancel` | `schedule_email_sms_log:edit` | Cancel. Audited |
| `GET /communications/logs` | `email_sms_log:view` | Delivery log. Filters: `channel`, `status`, `event_key`, `batch_id`, `scheduled_message_id`, `date_from` (inclusive), `date_to` (exclusive), `q` |
| `GET /communications/logs/{id}` | `email_sms_log:view` | One entry, with its content |
| `POST /communications/logs/resend` | the channel `:add` | Re-queue failed logs. Audited |

### Login credentials

| Method and path | Permission | Purpose |
|---|---|---|
| `GET /communications/login-credentials/users` | `login_credentials_send:view` | Accounts, with their resolved email and phone |
| `POST /communications/login-credentials` | `login_credentials_send:add` | Send each user their username and a single-use set-password link (72 h). Audited per user |

### Notice board

| Method and path | Permission | Purpose |
|---|---|---|
| `GET /notices` | `notice_board:view` | Manage notices (`?state=active\|upcoming\|expired`, `q`, `sort`), with read counts |
| `POST /notices` | `notice_board:add` | Create a notice. The body is sanitised. Can notify the audience. Audited |
| `GET /notices/{id}` | `notice_board:view` | One notice |
| `PATCH /notices/{id}` | `notice_board:edit` | Update a notice. Audited |
| `DELETE /notices/{id}` | `notice_board:delete` | Delete (soft delete). Audited |
| `POST /notices/attachments` | `notice_board:add` or `notice_board:edit` | Upload an attachment (validated through `files.service`) |
| `GET /notices/feed` | any staff user | Active notices addressed to me (all staff, or my role) |
| `GET /notices/feed/{id}` | any staff user | Read one of those notices |
| `POST /notices/feed/{id}/read` | any staff user | Read receipt (idempotent) |
| `GET /portal/notices` | student or parent | Active notices for students, or for parents. Checks the portal feature `notice_board` and the `communicate` module |
| `GET /portal/notices/{id}` | student or parent | Read one notice |
| `POST /portal/notices/{id}/read` | student or parent | Read receipt |

### In-app notifications and dashboard

| Method and path | Permission | Purpose |
|---|---|---|
| `GET /notifications` | any user | My notifications (`?unread_only=`) |
| `GET /notifications/unread-count` | any user | Unread count |
| `POST /notifications/{id}/read` | any user (own notifications only, 404 otherwise) | Mark one read |
| `POST /notifications/read-all` | any user | Mark all read |
| `GET /dashboard/widgets` | staff | The widgets I hold `<key>:view` for, in the selected academic year (`?keys=` to filter) |

**Foundation follow-ups:**
- `GET /settings/modules` (`module_setting:view`)
- `GET /roles/options` (`role:view` or `user_account:view`)
- `GET /settings/public` now returns more fields (see F1)

## Tables

These are created only through `metadata.create_all` in tests. **The coordinator must add an Alembic revision.**

| Table | Purpose |
|---|---|
| `notification_event_settings` | One row per event (created on first edit; the registry supplies defaults). Columns: `email_enabled`, `sms_enabled`, `in_app_enabled`, `send_to_student`, `send_to_guardian`, `send_to_staff` |
| `notification_templates` | Email and SMS templates. `event_key` set means an event template (partial unique index on (`event_key`, `channel`)); `event_key` NULL means a custom template. Columns: `subject`, `body`, `provider_template_id`. Soft delete |
| `scheduled_messages` | Composed messages to send later. Columns: `channels` JSONB, `subject`, `email_body`, `sms_body`, `audience` JSONB (resolved at send time), `send_at`, `status` (scheduled, processing, sent, cancelled, failed), `batch_id` (unique), `recipient_count`, `processed_at`, `error`, `created_by_id` |
| `message_logs` | One row per recipient per channel. Columns: `channel`, `event_key`, `batch_id`, `scheduled_message_id`, recipient type/ref/user/name, `to_address`, `subject`, `body`, `html_body`, `status` (queued, sent, failed, skipped), `provider_message_id`, `error`, `attempts`, `sent_at`, `dedupe_key` (partial unique index), `created_by_id` |
| `notifications` | In-app inbox: `user_id` (CASCADE), `title`, `body`, `link`, `event_key`, `read_at` |
| `notices` | Columns: `title`, `body_html` (sanitised), `audience_all_staff`, `audience_role_ids` JSONB, `audience_students`, `audience_parents`, `publish_date`, `expiry_date`, `send_notification`, `notified_at`, `created_by_id`. Soft delete |
| `notice_attachments` | `notice_id` (CASCADE) and `file_id` (RESTRICT) |
| `notice_reads` | Read receipts: (`notice_id`, `user_id`), unique |

## The `notify()` API and the widget registry

Both are documented in `apps/backend/README.md` ("Messaging API for modules" and "Dashboard widgets").

```python
async def notify(db, event_key: str, recipients: Sequence[Recipient], context: dict[str, Any],
                 channels: Iterable[str | Channel] | None = None, *, queue: JobQueue | None = None,
                 dedupe_key: str | None = None, link: str | None = None,
                 actor_id: int | None = None, force: bool = False) -> NotifyResult
```

Recipient helpers (in `communications.recipients`):
- `student_recipients(db, ids, students=True, guardians=True)`
- `guardian_recipients`
- `staff_recipients`
- `user_recipients`
- `role_recipients`
- `Recipient(type=RecipientType.ADDRESS, email=..., phone=...)` for a raw address

```python
@register_widget(key, *, title, kind="stat"|"bar"|"donut"|"list", module=None, order=100, size="sm")
async def provider(db: AsyncSession, ctx: WidgetContext) -> dict | None  # ctx.user, ctx.academic_year, ctx.today
```

Modules add providers in `app/modules/<module>/widgets.py`, which is auto-imported.

## Jobs (`communications/jobs.py`)

| Job | Schedule | What it does |
|---|---|---|
| `deliver_messages(log_ids)` | enqueued by `notify()` | Locks each queued log (`FOR UPDATE SKIP LOCKED`), sends it, and records `sent` (with the provider id) or `failed` (with the error). A retry after success does nothing |
| `dispatch_scheduled_messages` | cron, every minute | Three steps, listed below |
| `send_birthday_wishes` | cron, 07:00 UTC | Sends the `birthday` event to active students and staff born today. Feb 29 birthdays fall on Feb 28 in non-leap years. Uses `dedupe_key=birthday:<date>`. The event is off by default |

`dispatch_scheduled_messages` does three things:
1. It fans out the scheduled messages that are due. The rows are locked with SKIP LOCKED and switched to `sent` in the same transaction as their logs, which makes the dispatch idempotent. Each run also uses `dedupe_key=scheduled:<id>`.
2. It sends the "notice published" notifications that have become due.
3. It re-dispatches logs that have been stuck in `queued` for more than 10 minutes.

## Frontend

### Routes

All nav items below were flipped to `ready`.

| Route | Page |
|---|---|
| `/admin` | Dashboard: stat cards; accessible SVG/CSS bar charts; my-notices card; quick links |
| `/admin/communicate/notices` | "Manage" tab: CRUD sheet with a minimal rich-text editor, audience, dates, attachments and a notify switch. "My notices" tab: the reader view |
| `/admin/communicate/email` | Composer, email channel |
| `/admin/communicate/sms` | Composer, SMS channel (character and segment counter) |
| `/admin/communicate/log` | Log with filters, a detail sheet (HTML in a sandboxed iframe) and resend for failed messages |
| `/admin/communicate/scheduled` | Scheduled list with cancel |
| `/admin/communicate/login-credentials` | Pick users and channels, then send |
| `/admin/communicate/email-templates` | Event templates and custom templates, with an editor that has variable chips and a live server preview |
| `/admin/communicate/sms-templates` | Same as the email templates page, for SMS |
| `/admin/settings/notifications` | Event × channel switches plus recipient flags |

The composer (email and SMS routes) includes the audience builder: whole school, roles, class/section, and individual people (search), plus a recipient count. It can load a template and send now or schedule.

- **Top bar:** `NotificationBell` sits in the admin top bar. It polls the unread count every minute and marks notifications read. It follows only in-app (relative) links.
- **i18n:** new `communications` namespace. The `dashboard` namespace was rewritten (it belongs to this module).
- **Tests:** Vitest covers `template-preview.test.tsx` (4) and `audience-builder.test.tsx` (3).

## F1–F5 (foundation follow-ups)

- **F1.** `GET /settings/public` now also returns `week_start_day`, `attendance_mode`, `modules`, `student_portal` and `parent_portal`, next to the name, logo, locale, `is_rtl`, currency and date format it already returned. It does not return address, email, phone, extra or the current year.
  - On the frontend, `PublicSettings` makes these fields required, and `useFeatureFlags()` reads only the public settings. The `GET /settings` fallback and its permission check were removed.
  - Mock `publicSettings()` was updated to match.
- **F2.** New `GET /settings/modules` (`module_setting:view`) returns `{modules, student_portal, parent_portal, updated_at}`.
  - The Modules page uses it and needs only `module_setting:view` (it used to require `general_setting:view`).
  - Saving through `PUT /settings/modules` now also invalidates this query.
  - A mock handler was added.
- **F3.** New `GET /roles/options` (`role:view` or `user_account:view`; `?q=`, `?active_only=`) returns `Page[{id, name, is_superadmin}]`. The full `GET /roles` still requires `role:view`. On the Users page:
  - the role filter always shows and uses `/roles/options`;
  - a "New staff account" dialog calls `POST /users` (username, email, role, password with confirmation, must-change);
  - a "Change role" row action calls `PATCH /users/{id}` (staff only, not yourself);
  - a mock handler was added for `/roles/options`.
- **F4.**
  - `week_start_day` uses 0 = Monday on both sides. The backend documents it in its model comment, and the frontend in `WEEK_DAYS` and the `weekday_0..6` labels. They were already consistent, and a backend test now pins it.
  - Audit log dates were fixed on both sides. The backend treats naive `date_from`/`date_to` as UTC and documents `date_from` as inclusive and `date_to` as exclusive. The frontend used to send naive `T00:00:00`/`T23:59:59`, which lost the last second and ignored the timezone. It now sends the start of the local day and the start of the next local day as UTC ISO instants (`localDayRange`, reused in the message log).
- **F5.** `CORS_ORIGINS=http://localhost:3000,http://localhost:3100` in `apps/backend/.env` and `.env.example`.

## Ported vs. deliberately changed from legacy

**Ported:**
- email and SMS templates;
- per-event notification settings with recipient flags;
- composing to groups, roles, classes/sections and individuals, now or scheduled;
- the message log;
- notices with audience and publish/expiry dates;
- in-app notifications;
- the login-credentials send;
- dashboard widget permissions keyed by the legacy widget names.

**Changed:**
- **No plain-text passwords.** Login credentials are a username plus a 72 h set-password link (a `password_reset_tokens` row).
- **Templates are sandboxed Jinja2.** Variables are autoescaped in HTML, and the HTML is sanitised after rendering. Unknown variables are rejected on save. Missing values render as empty strings; legacy left `{{key}}` in place for email or printed the key name for SMS.
- **Delivery is asynchronous and per recipient.** Messages go through ARQ, and every recipient and channel gets its own logged status and provider id. Legacy sent synchronously and swallowed provider errors.
- **Scheduled dispatch is locked and idempotent**, with the audience resolved at send time. Legacy re-sent on overlapping cron runs, had an unauthenticated cron endpoint and passed the title as the DLT template id.
- **Birthday wishes are a real daily job** that can be switched off (legacy was manual only).
- **Notice HTML is allowlist-sanitised** on the server (legacy stored raw TinyMCE HTML). Attachments go through the files service (MIME sniffing, random names, signed URLs).
- **Notices use separate audience flags**: all staff, roles, students, parents. Read receipts are rows.
- **Push notifications are replaced by in-app notifications.** Firebase push was tied to the vendor's app, so there is no FCM.
- **Legacy bugs were not ported**: the vehicle-delete copy-paste, the broken test SMS, empty SMS bodies and the birthday push key typo.

## Missing / follow-ups

- **Alembic revision** for the eight tables above (coordinator).
- **No attachments on composed emails** (legacy `email_attachments`). The `EmailMessage` integration has no attachment support; see Requests.
- **Event wiring is not done yet.** Fees, attendance, exams, HR, auth and students still need to call `notify()` for their events (`fee_*`, `absent_student`, `exam_result_published`, `leave_status`, `student_admission`, `homework_assigned`).
  - `auth` still sends `password_reset` through its fixed file template. Switching it to `notify("password_reset")` would make it editable.
  - A fee-reminder cron belongs to the fees module (it can use `fee_due_reminder` with `dedupe_key`).
- **Widgets owned by other modules are not registered yet**: fees, finance, attendance and leave widgets. They should go in each module's `widgets.py`.
- **Missing UI:**
  - no portal notice page (the backend is ready: `/portal/notices`);
  - no portal notification bell;
  - scheduled-message editing exists in the API but not in the UI (only cancel);
  - no MSW mock handlers for the communications and dashboard endpoints (tests use `server.use`).
- **No `POST /users` mock**, so "New staff account" does not work in MSW mock mode.
- **Staff link in "New staff account" is not wired.** The dialog does not link a staff record yet (`staff_id` is optional in the API), because there is no staff picker endpoint until the HR module lands.
- **Unread counts are polled.** There is no websocket or SSE.
- **SMS segments are a GSM-7 approximation** (Unicode SMS would use 70/67 characters).

## Requests

- **Coordinator:**
  - Alembic revision for `notification_event_settings`, `notification_templates`, `scheduled_messages`, `message_logs`, `notifications`, `notices`, `notice_attachments` and `notice_reads`.
  - Enable the ARQ worker in deployments so the cron jobs run.
- **Foundation, integrations:** attachment support in `EmailMessage` / `SmtpEmailSender`, needed for composed email attachments.
- **Foundation, shared i18n:** I added `validation.invalid_username`, plus `users.*` keys for the new dialogs, as the F3 owner. Please keep them.
- **Heads-up (a mistake on my side):** while linting I once ran `ruff check --fix` over the whole `tests/modules` directory. That may have applied safe autofixes (import sorting and similar) to other agents' test files: attendance, students, fees, hr, exams. The full backend suite still passes (450). Those agents may see small formatting-only diffs.
- **No new dependencies.** Charts are plain SVG, and the rich-text editor is contentEditable with a server-side sanitiser.
