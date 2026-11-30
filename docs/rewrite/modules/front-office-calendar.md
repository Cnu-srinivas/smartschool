# Module report: `front_office` and `calendar` (Front Office, Annual Calendar, Calendar & To-do)

Owner: phase-4 front office / calendar agent. Legacy references: `docs/41-module-front-office.md` and the calendar parts of `docs/44-module-calendar-chat-notifications.md` (§1 Calendar & To-do, §2 Annual Calendar).

Nav items completed (all `ready`): `admission_enquiries`, `visitors`, `phone_call_logs`, `postal_dispatch`, `postal_receive`, `complaints`, `front_office_setup`, `annual_calendar`, `holiday_types`, `calendar`, plus a new portal item `calendar` (`/portal/calendar`, module and portal feature `calendar_to_do_list`).

## Package layout

```
apps/backend/app/modules/front_office/
  models.py            lookups, enquiries + follow-ups, visitors, phone calls, postal records, complaints
  schemas.py           FrontOffice* request/response models
  repository.py        queries (bulk name lookups, usage counts, pickers, enquiry stats)
  service.py           setup lookups, picker options, file helpers, public helper record_public_complaint()
  enquiry_service.py   enquiries, follow-ups, convert, stats
  records_service.py   visitor book, phone calls, postal dispatch/receive, complaints
  router.py            /front-office/setup/*, /front-office/options/*; includes routes_enquiries + routes_records
  widgets.py           enquiry_overview_widget, converted_leads_widget
apps/backend/app/modules/calendar/
  models.py            holiday types, annual entries (+ class-section links, owned attendance holidays), events (+ role / class-section links), to-dos
  schemas.py           Calendar* models
  repository.py        queries (visibility clauses, overlaps, links)
  annual_service.py    holiday types, annual entries, attendance holiday sync, public_entries() for the CMS
  service.py           events, to-dos, staff feed, portal feed
  router.py            /calendar/* and /portal/students/{id}/calendar, /portal/calendar/todos
apps/frontend/src/features/front-office/   api.ts, schemas.ts, components/ (7 pages + shared pickers/attachments)
apps/frontend/src/features/calendar/       api.ts, schemas.ts, utils.ts, components/ (holiday types, annual calendar, calendar views, to-dos, portal page)
apps/frontend/src/mocks/front-office-handlers.ts, calendar-handlers.ts
```

## Tables (new)

| Table | Purpose / key constraints |
|---|---|
| `front_office_visitor_purposes` | Lookup (name, description, is_active); unique `lower(name)` among live rows; soft delete |
| `front_office_complaint_types` | Lookup, same shape |
| `front_office_sources` | Lookup (enquiry and complaint source) |
| `front_office_references` | Lookup (enquiry reference) |
| `front_office_enquiries` | Lead: name, phone, email, address, description, note, `enquiry_date`, `next_follow_up_date`, `class_id`→classes, `source_id`, `reference_id`, `assigned_staff_id`→staff, `no_of_children` (CHECK 1–20), `status` (active/passive/won/lost/dead), `created_by_user_id`, `online_admission_id`→online_admissions (unique), `converted_at`, `converted_by_user_id`; soft delete |
| `front_office_enquiry_follow_ups` | enquiry_id, follow_up_date, next_follow_up_date, response, note, created_by_user_id |
| `front_office_visitors` | purpose_id, name, phone, email, `id_proof` (text), `id_proof_file_id`→files, `number_of_persons` (CHECK 1–500), visit_date, check_in_time, check_out_time (CHECK out ≥ in), `meeting_with` (staff/student/other) with CHECK that exactly the matching `staff_id`/`student_id` is set, note; soft delete |
| `front_office_phone_calls` | call_type (incoming/outgoing), name, phone, call_date, follow_up_date, `duration_minutes` (CHECK 0–1440), description, note; soft delete |
| `front_office_postal_records` | `kind` (dispatch/receive), reference_no, to_title, from_title, address, note, postal_date, `attachment_file_id`; CHECK dispatch→to_title, receive→from_title; soft delete |
| `front_office_complaints` | complaint_type_id, source_id, complainant_name, phone, email, complaint_date, description, assigned_staff_id→staff, action_taken, note, `status` (open/in_progress/resolved/closed), resolved_on, attachment_file_id; soft delete |
| `calendar_holiday_types` | name (unique `lower(name)` live), color `#rrggbb`, `counts_as_holiday`, is_active, sort_order; soft delete |
| `calendar_annual_entries` | academic_year_id, holiday_type_id, title, description, start_date ≤ end_date, `audience` (school/class_sections), `is_public` (website), created_by_user_id; soft delete |
| `calendar_annual_entry_class_sections` | entry_id, class_section_id (unique pair) |
| `calendar_annual_entry_holidays` | entry_id, `attendance_holiday_id` (unique, **no FK**: the attendance module owns that row), date, class_section_id — which attendance holidays an entry created |
| `calendar_events` | title, description, start/end date, start/end time (both NULL = all day; CHECKs pair + order), color, `audience` (private/public/staff/roles/students/class_sections), created_by_user_id; soft delete |
| `calendar_event_roles` | event_id, role_id (unique pair) |
| `calendar_event_class_sections` | event_id, class_section_id (unique pair) |
| `calendar_todos` | user_id (staff, student or parent account), title, due_date, is_done, done_at |

All FKs are `ON DELETE RESTRICT`. No Alembic revision was written (coordinator).

## Endpoints (`/api/v1`)

### Front office
| Method + path | Permission |
|---|---|
| GET `/front-office/setup/{kind}` (`visitor-purposes`, `complaint-types`, `sources`, `references`) | any front office `:view` key (the forms need the lists) |
| POST / PATCH `{id}` / DELETE `{id}` `/front-office/setup/{kind}` | `front_office_setup:add/edit/delete` (delete → 409 `in_use` while live records use it) |
| GET `/front-office/options/{staff,classes,class-sections,students}` | any front office `:view` key |
| GET `/front-office/enquiries` (status, class_id, source_id, reference_id, assigned_staff_id, date range, `follow_up_due`, exact `phone`), GET `/stats`, GET `/{id}` | `admission_enquiry:view` |
| POST `/front-office/enquiries` | `admission_enquiry:add` |
| PATCH `/front-office/enquiries/{id}` (incl. status) | `admission_enquiry:edit` |
| DELETE `/front-office/enquiries/{id}` | `admission_enquiry:delete` (409 `enquiry_converted` once converted) |
| POST `/front-office/enquiries/{id}/convert` | `admission_enquiry:edit` |
| GET / POST `/front-office/enquiries/{id}/follow-ups`, DELETE `/{fid}` | `admission_enquiry_follow_up:view/add/delete` (a status change sent with a follow-up also needs `admission_enquiry:edit`) |
| GET/POST `/front-office/visitors`, GET/PATCH/DELETE `/{id}`, POST `/{id}/check-out` | `visitor_book:view/add/edit/delete` |
| POST / GET / DELETE `/front-office/visitors/{id}/id-proof` | edit / **view** / edit |
| `/front-office/phone-calls` CRUD | `phone_call_log:*` |
| `/front-office/postal/dispatch` CRUD + `/{id}/attachment` (POST/GET/DELETE) | `postal_dispatch:*` |
| `/front-office/postal/receive` CRUD + `/{id}/attachment` | `postal_receive:*` |
| `/front-office/complaints` CRUD + `/{id}/attachment` | `complaint:*` |

### Calendar
| Method + path | Permission |
|---|---|
| GET `/calendar/holiday-types` | `holiday_type:view` or `annual_calendar:view` |
| POST / PATCH / DELETE `/calendar/holiday-types[/{id}]` | `holiday_type:add/edit/delete` (delete → 409 `in_use`) |
| GET `/calendar/annual-entries` (academic year, holiday_type_id, date range, class_section_id, q), GET `/{id}` | `annual_calendar:view` |
| POST / PATCH / DELETE `/calendar/annual-entries[/{id}]` | `annual_calendar:add/edit/delete` |
| GET `/calendar/options/class-sections` | `annual_calendar:view` or `calendar_todo:view` |
| GET `/calendar/options/roles` | `calendar_todo:view` |
| GET `/calendar/feed?start&end` (≤ 100 days) | `calendar_todo:view` |
| GET `/calendar/events`, GET `/{id}` (only visible ones; 404 otherwise) | `calendar_todo:view` |
| POST / PATCH / DELETE `/calendar/events[/{id}]` | `calendar_todo:add/edit/delete` + creator or superadmin (403 otherwise) |
| GET / POST / PATCH / DELETE `/calendar/todos[/{id}]` (own only; 404 otherwise) | `calendar_todo:view/add/edit/delete` |
| GET `/portal/students/{student_id}/calendar?start&end` | portal user + ownership (404) + module/feature `calendar_to_do_list` (403 `feature_disabled`) |
| GET / POST / PATCH / DELETE `/portal/calendar/todos[/{id}]` | portal user (own to-dos) + feature |

Lists return `Page[T]`; the feeds return `CalendarFeed {start, end, items[]}` (items: `kind` event/holiday/todo, dates, times, color, audience, holiday type, `counts_as_holiday`, `is_done`, `can_edit`). Binary downloads use `files.service.file_response` (`Content-Disposition: attachment`, `nosniff`, sandbox CSP).

## Business rules

### Front office
- **Lookups by id.** Enquiries/complaints/visitors reference lookups by id (legacy stored, and truncated, the text). Inactive values cannot be newly chosen; existing records keep them. Deleting a value still used by a live record → 409 `in_use` with `usage_count`; the list shows the usage count.
- **Enquiry follow-ups** move the enquiry's `next_follow_up_date` (legacy left it stale). Deleting the latest follow-up falls back to the previous one's next date. `is_overdue` = open lead (active/passive) whose next follow-up is before today (school timezone); `?follow_up_due=true` lists open leads due today or overdue.
- **Convert** (`POST /enquiries/{id}/convert`, body = admissions `ApplicationFields`: class-section, child's name, gender, date of birth, guardian…; the UI pre-fills guardian name/phone/email/address from the enquiry) creates a `submitted` online admission application through `admissions.service.create_staff_application` and, in the same transaction, sets the enquiry to `won` with `online_admission_id`, `converted_at`, `converted_by_user_id` and clears the next follow-up. The application is then approved/rejected in Online Admission (which creates the student). Refused: already converted (409 `already_converted`), lost/dead leads (409 `enquiry_closed`), online admission module off (409 `module_disabled`). A converted enquiry stays `won` and cannot be deleted (409 `enquiry_converted`). The read model shows the application's reference number and status.
- **Visitors**: `meeting_with` staff/student/other with exactly the matching target (schema validator + DB CHECK); switching the target clears the other one. Check-out defaults to now in the school timezone, must not be before check-in, and is refused twice. The **ID proof scan** is a validated private upload (pdf/jpg/jpeg/png/webp, sniffed content, size limit, random storage name) downloadable **only** through `GET /front-office/visitors/{id}/id-proof` with `visitor_book:view`; it is never exposed to the portal. Replacing or removing it, or deleting the visitor, deletes the file.
- **Postal**: dispatch and receive share a table, but every query filters on `kind` and each kind has its own endpoints and permission, so a dispatch id never resolves on the receive endpoints (legacy deleted across kinds). Dispatch requires `to_title`, receive `from_title` (cannot be cleared).
- **Complaints**: status open → in_progress → resolved/closed; resolving sets `resolved_on` (today unless given, not before the complaint date); reopening clears it. Attachment like postal (pdf, images, doc/docx).
- **XSS**: all text is stored as entered and returned verbatim in JSON; the UI renders it as React text (never `dangerouslySetInnerHTML`). Tests assert that `<script>` payloads round-trip unchanged.
- Every mutation is audited (`front_office_*` entity types; conversions as `convert`, uploads as `upload_id_proof` / `upload_attachment`).

### Annual calendar
- **Holiday types** have a colour, `counts_as_holiday` and `is_active`. Holiday (counts), Vacation (counts) and Activity (does not) are created on first use when the table is empty (`annual_service.ensure_default_types`). A type used by live entries cannot be deleted.
- **Entries** belong to the request's academic year and must lie inside it; span ≤ 366 days; audience = whole school or ≥ 1 active class-section.
- **Days off are single-sourced in attendance.** When an entry's type counts as a holiday, the entry *owns* one `attendance_holidays` row per date (school-wide, or per targeted class-section), created/renamed/removed through `attendance.service.sync_owned_holidays`. Rules:
  - a date that already has a holiday row the entry does not own (added by hand in attendance, or by another entry), or a section date that already has a school-wide row, is left alone and not owned, so deleting the entry never removes someone else's holiday;
  - when an entry gives up dates (edit, delete, type flag turned off), overlapping counting entries are re-synced and take those dates over;
  - turning a type's `counts_as_holiday` on/off re-syncs every entry of that type;
  - if an owned attendance holiday was deleted directly in attendance, the next save of the entry recreates it.
  The read model shows `holiday_days` (owned attendance holidays). HR working days, attendance percentages, auto-absent and the portal attendance calendar therefore pick up annual-calendar holidays without reading this module.
- `is_public` marks entries for the public website; `annual_service.public_entries(db, year_id)` is the helper for the CMS.

### Calendar & to-do
- **Event audiences**: `private` (creator only), `public` (everyone), `staff` (all staff), `roles` (staff with the chosen roles), `students` (all students and parents), `class_sections` (students/parents of the chosen sections). Staff see their own events, every shared event, and role events of their own role (superadmins see all role events); never someone else's private event. Portal users see public, students and their class-section's events (class-section of the selected academic year's enrollment).
- Only the creator (or a superadmin) may edit/delete an event (403), in addition to `calendar_todo:edit/delete`. Changing the audience drops the old audience's targets.
- **To-dos** are per account (staff, student or parent); every read/mutation is filtered by owner (404 for anyone else, including staff on portal to-dos). `done_at` is set/cleared with `is_done`; `is_overdue` = open and due before today.
- **Feeds** merge visible events, annual entries (if the `annual_calendar` module is on; portal: school-wide + the child's class-section only) and the caller's own to-dos for a ≤ 100-day range. Month (whole weeks from the school's `week_start_day`), week and agenda (30 days) views are built from the feed in the UI.

## Ported vs changed vs legacy

| Legacy | Rewrite |
|---|---|
| Lookups copied as text into records, silently truncated | FK ids; renames propagate; delete refused while used |
| Enquiry "won" only a status; no link to admission | Convert creates an online admission application and links it |
| Follow-up did not update the enquiry's follow-up date; status change unchecked/unaudited | Follow-up moves the date; status validated, permission-checked, audited |
| `ON DELETE CASCADE` staff/class → enquiries/visitors | RESTRICT everywhere; soft deletes |
| Visitor add/edit/download without permission; student panel IDOR on any visitor's ID proof | Every endpoint permission-checked; ID proof only via `visitor_book:view`; no portal exposure |
| Postal delete by id without type filter; receive edit checked `view` | Kind-scoped endpoints, queries and permissions |
| Complaint description rendered unescaped (public stored XSS); attachments never deleted | Plain text rendered by React; files deleted with the record; `record_public_complaint()` for the CMS stores plain text |
| Adds through `index()` needed only `view` | `:add` required |
| Holiday CRUD and type CRUD without permission checks; GET delete; colour hard-coded; `to_date` 23:59 | Permission-checked; colour per type; dates |
| Annual calendar ignored by attendance; staff must mark "Holiday" by hand | Holiday-type entries create attendance holidays (single source in attendance) |
| Staff calendar showed every past session's holidays | Feed limited to the requested range |
| `events.event_for` polymorphic varchar; student could delete any event; `protected` meant all staff; staff/student task id collision | Explicit audience + link tables; creator-only changes; to-dos in their own table keyed by user |
| Calendar e-mail reminder cron | Not ported yet (see gaps) |

## Edits outside my packages (all additive)

1. `apps/backend/app/modules/attendance/service.py`: new public `sync_owned_holidays(db, actor, *, owned_ids, wanted, name)` (+ `HolidayKey` alias) at the end of the file. No existing function changed.
2. `apps/backend/app/modules/admissions/service.py`: new `ApplicationBrief` dataclass, `create_staff_application(db, actor, data, *, source)` (flushes + audits, caller commits) and `application_briefs(db, ids)`; imports `dataclass` and `ApplicationFields`. No existing function changed.
3. `apps/frontend/src/config/navigation.ts`: `status: "ready"` for the 10 items above.
4. `apps/frontend/src/config/portal-navigation.ts`: new item `calendar` (`/portal/calendar`, icon `CalendarRange`, module + feature `calendar_to_do_list`).
5. `apps/frontend/src/messages/en.json`: new namespaces `frontOffice` and `calendar`; one shared key `portal.nav.calendar` ("Calendar") for the new portal item.
6. `apps/frontend/src/mocks/handlers.ts`: imports + spreads `frontOfficeHandlers` and `calendarHandlers`.

## Frontend

- Admin routes: `/admin/front-office/{enquiries,visitors,phone-calls,postal-dispatch,postal-receive,complaints,setup}`, `/admin/academics/annual-calendar`, `/admin/academics/holiday-types`, `/admin/calendar`; portal `/portal/calendar`.
- Enquiries: stat cards (this month / active / won / follow-ups due), filters (status, source, dates, due only), overdue highlighting, create/edit sheet, detail sheet with follow-up timeline + add follow-up (+ optional status change) and the convert dialog (pre-filled guardian).
- Visitor book: filters (meeting with, inside/checked out, dates), check-out action, form with staff/student pickers, ID proof scan upload/download/remove (after the first save the sheet stays open on the record).
- Postal (one component, `kind` prop), complaints (status/resolution, attachment), phone calls, setup (tabs for the four lookups with usage counts).
- Annual calendar (list + sheet with type hint "day off / working day", class-section audience, website flag; toasts the number of attendance days off) and holiday types (colour swatches, counts-as-holiday).
- Calendar: month / week / agenda views, item details dialog (edit/delete own events, link to the annual calendar for holidays), event sheet with audience pickers (roles, class-sections) and colour, to-do panel. The portal page reuses the views (month/agenda) and the to-do panel against the portal endpoints.
- Pickers use module-owned option endpoints, so a receptionist does not need `class:view` / `staff:view`.
- Tests: `features/calendar/utils.test.ts` (week/month ranges, ordering, event form rules/body) and `features/front-office/components/enquiry-forms.test.tsx` (enquiry validation, convert dialog pre-fill and required fields).

## Checks

- Backend: `ruff check` and `ruff format --check` clean for my packages and edits; `pytest tests/modules/front_office tests/modules/calendar`: 36 passed (front office 19, calendar 17 incl. unit tests of `sync_owned_holidays`); `mypy app/modules/front_office app/modules/calendar` clean.
- Frontend: `npm run typecheck` clean; `npm run lint` clean for my files (the only errors are in other agents' in-progress files `features/custom-fields`, `features/homework`); `npm run test`: 27 files / 141 tests passed.

## Remaining gaps

- **Reminders**: no follow-up or calendar-event reminder job yet — there is no suitable `notify()` event (see requests).
- The portal **visitor book** page (portal feature `visitor_book`) is not built; ID proofs would stay staff-only anyway.
- Public website forms (contact us / complaint) belong to the CMS module; `front_office.service.record_public_complaint()` and `calendar.annual_service.public_entries()` are ready for it.
- Entries are scoped to one academic year; an entry crossing two years must be split.
- Recurring events are not supported (legacy had none either).
- `ar.json` has no translations for the new namespaces (falls back to English).

## Requests

1. **Alembic revision** for the 17 tables above (keep the partial unique indexes on lookup/holiday-type names and the CHECK constraints). `calendar_annual_entry_holidays.attendance_holiday_id` intentionally has no FK.
2. **Seeds**: call `app.modules.calendar.annual_service.ensure_default_types(db)` (idempotent; also called lazily). Consider granting the Receptionist role the front office keys (legacy default) and every staff role `calendar_todo:*`.
3. **Communications events** (platform owner): `enquiry_follow_up_due` (to the assigned staff) and `calendar_event_reminder` (audience of an event, N days before) so a daily `jobs.py` can send reminders.
4. **Data migration**: legacy `enquiry`/`follow_up`/`visitors_book`/`general_calls`/`dispatch_receive`/`complaint` and the text masters map to the tables above (create lookup rows from distinct texts; `general_calls.call_duration` text → `duration_minutes`); `holiday_type`/`annual_calendar` → `calendar_*` (then run the sync per counting entry); `events` → `calendar_events` (`public`→public, `private`→private, `sameforall`/`protected`→roles/staff) and `task` rows → `calendar_todos`.
5. **Shared messages**: optional `dashboard.series.{Active,Passive,Won,Lost,Dead}` translations for the enquiry donut (labels are English today).
