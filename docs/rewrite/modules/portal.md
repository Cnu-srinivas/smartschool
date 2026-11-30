# Student & parent portal (phase 3)

Owner: portal agent. Functional reference: `docs/50-student-parent-portal.md`. None of its §9 security findings are reproduced here (see "Security" below).

## 1. Pages (`apps/frontend/src/app/(portal)/portal/...`)

Every page is a thin server component rendering one client component from `src/features/portal/components/`. All pages are mobile-first, have loading skeletons, empty states, error states (a 403 `feature_disabled` renders the friendly "not enabled" page instead of the generic error) and toasts on mutations. Every string is in the `portal` i18n namespace. Pages that show a student's data use `usePortalChild()`. They are keyed by the student id, so switching child resets local page state.

| Route | Component | Content |
|---|---|---|
| `/portal` | `portal-dashboard.tsx` | Student card (photo, class, roll, admission no., year). Stat cards for year-to-date attendance %, fee balance (overdue or next due), unread notifications and pending leave requests. Cards for upcoming exams, latest notices and latest published result. Sections switched off by the school are omitted. |
| `/portal/profile` | `profile-page.tsx` | Read-only profile: personal, contact, parents/guardians, documents (download) and timeline (visible entries only, shown when `student_timeline` is on). A banner says to contact the office for corrections. |
| `/portal/attendance` | `attendance-page.tsx` | Month calendar (week starts on the school's `week_start_day`; colour per type; holidays and weekly offs). Previous/next month, stat cards (%, present, working days), and a legend with counts. |
| `/portal/leave` | `leave-page.tsx` | Leave requests (paged), status badges, school note, document download, and cancel of pending requests (confirm dialog). The apply dialog has dates, a reason and an optional attachment uploaded through `POST /portal/uploads`. |
| `/portal/timetable` | `timetable-page.tsx` | Week view in school-week order; today is highlighted. Shows subject, code, time, teacher and room. |
| `/portal/exams` | `exams-page.tsx` | Tabs (`?tab=`) for results (published only, marksheet PDF), schedule (grouped by exam) and admit cards (PDF). |
| `/portal/exams/[examId]` | `exams-page.tsx` | Result detail: subjects, marks/grade/pass, totals, division, rank, teacher remark, marksheet PDF. |
| `/portal/fees` | `fees-page.tsx` | Tabs (`?tab=`) for fees due, payments and bank slips. **Fees due:** stat cards, one table per invoice (amount, discount, paid, fine, balance, status) with line selection and a sticky action bar showing "Pay online" and "Upload bank slip". **Payments:** receipt PDF per payment. **Bank slips:** status, school note, slip download, and the receipt once approved. A `?cancelled=` banner appears after a provider cancel. |
| `/portal/fees/payment-return` | `payment-return-page.tsx` | Provider return page (see §4). |
| `/portal/notices`, `/portal/notices/[noticeId]` | `notices-page.tsx` | Searchable, paged list with a "new" badge. The detail page renders the server-sanitised HTML with attachments (signed URLs) and sends the read receipt on open. |
| `/portal/notifications` | `notifications-page.tsx` | In-app notifications: unread-only switch, mark one read, mark all read. Links are followed only if they are in-app paths. |
| `/portal/account` | `account-page.tsx` | Account details and an inline change-password form (`POST /auth/password/change`; adopts the rotated session). The user-menu dialog still works too. |

Navigation (`src/config/portal-navigation.ts`):

- `profile`, `fees`, `timetable`, `attendance`, `exams` and `notices` are flipped to `ready`.
- New items were added: `leave` (module `student_attendance`, feature `apply_leave`) and `notifications`.
- `/portal/account` is not in the nav. It is reachable by URL (see request R4).
- The shell already hides items whose module or panel feature is off.

Binary downloads use `api.download(path, fallbackName)` everywhere (marksheet, admit card, receipt, slip, documents, leave document). There is no base64.

## 2. Endpoints

### Added: `app/modules/portal/` (router prefix `/portal`, tag `portal`)

Every route uses `require_portal_user()`. Staff get 403. The service checks the module plus the panel feature (403 `feature_disabled`), then ownership through `app.core.ownership.ensure_student_access` (404 `not_found`, so existence is not revealed).

| Method and path | Gate | Notes |
|---|---|---|
| GET `/portal/students/{sid}/summary` | ownership; each section by its own toggle | Dashboard. A section is `null` when its module or feature is off: `attendance` (daily records from year start to today, same % rule as the attendance reports), `fees` (current-year account: balance, fines, overdue, next due), `upcoming_exams` (next 5 papers), `latest_result`, `latest_notices` (5), `pending_leave_requests`. `unread_notifications` is always present. |
| GET `/portal/students/{sid}/profile` | ownership | Read-only profile, current enrollment, linked guardians, documents, timeline (`null` when `student_timeline` is off; only `is_visible_to_student` entries). `can_edit` is always false (see gaps). |
| GET `/portal/students/{sid}/documents/{doc_id}/download` | ownership; the document must belong to `sid` | File response. |
| GET `/portal/students/{sid}/timeline/{entry_id}/file` | `student_timeline`; ownership; visible entries only | File response. |
| GET `/portal/students/{sid}/timetable` | `class_timetable` + `academics`; ownership | Week entries of the student's class-section in the requested or current year, plus `week_start_day`. Empty when the student is not enrolled. |
| GET `/portal/students/{sid}/admit-cards` | `examinations` + `examination`; ownership | Exams the student is assigned to in the year that have schedule rows (built from `exams.results_service.portal_schedule`). |
| GET `/portal/students/{sid}/admit-cards/{exam_id}/admit-card.pdf` | same | Only the requesting student's card (`results_service.admit_card_pdf` with that `exam_student_id`). |
| GET `/portal/students/{sid}/leave-requests/{leave_id}/document` | `apply_leave` + `student_attendance`; ownership; the leave must belong to `sid` | The document is visible to the whole family, not just the uploader. |
| POST `/portal/uploads` (multipart `file`) | portal user | Validated through `files.service.save_upload` (extension, sniffed content, size). Allowed: pdf, jpg/jpeg, png, webp, doc/docx. Category `portal_upload`. Audited. The attendance module accepts the returned id as `document_file_id` only from the same uploader. |

No tables were added and no migrations. The module reads only other modules' services, repositories and models:

- attendance (repo, `Tally`, leave model)
- exams (`results_service`)
- fees (`billing.student_account`)
- communications (`notices.portal_feed`, `repository.unread_count`)
- academics (`read_class_timetable`)
- students (documents, timeline, categories, houses)
- dashboard (`school_today`)
- files

Tests are in `apps/backend/tests/modules/portal/` (14 tests). They cover:

- happy paths for every endpoint;
- 403 for staff and 401 anonymous;
- 422 validation;
- ownership: a parent reading another family's child, a student reading a sibling or a stranger, and a document or leave of another student through my id, all 404;
- every toggle (a section `null`, or 403 `feature_disabled`) and the student vs parent panels;
- upload rejection (spoofed PDF, disallowed type).

### Used, existing (other modules)

- attendance: `GET /portal/students/{sid}/attendance?year&month`; `GET|POST /portal/students/{sid}/leave-requests`; `POST .../{id}/cancel`
- exams: `GET /portal/students/{sid}/exam-results`, `/{exam_id}`, `/{exam_id}/marksheet.pdf`; `GET /portal/students/{sid}/exam-schedule`
- fees: `GET /portal/fees/students/{sid}/account`, `/payments`; `GET /portal/fees/payments/{pid}/receipt?format=pdf`; `GET|POST /portal/fees/students/{sid}/offline-payments`; `GET /portal/fees/offline-payments/{id}/slip`
- payments: `GET /portal/fees/gateways`; `POST /portal/fees/checkout`; `GET /portal/fees/checkout/{ref}`; `POST /portal/fees/checkout/{ref}/verify`
- communications: `GET /portal/notices`, `/{id}`, `POST /{id}/read`; `GET /notifications`, `/unread-count`, `POST /{id}/read`, `/read-all`
- auth / settings: `POST /auth/password/change`; `GET /settings/public` (module and portal toggles)

## 3. Ownership and toggles

- **Backend (authoritative).** Every student-scoped read or write checks `ensure_student_access`:
  - a student sees only `users.student_id`;
  - a parent sees only the children linked to `users.guardian_id` through `student_guardians`;
  - any other id returns 404.
- **Frontend, child selection.** `PortalChildProvider` only ever selects one of `me.children`. A stale or forged `ss.portal.child_id` in localStorage falls back to the first child (covered by a test).
- **Frontend, toggles.** `usePortalFeature(feature, module)` reads `GET /settings/public` (`modules`, `student_portal` or `parent_portal` depending on `me.user_type`):
  - `PortalSection` renders the "This section is not enabled" page when a section is off;
  - the nav hides the section;
  - the dashboard drops the section's cards (the backend returns `null`).
- **Feature map:**
  - fees: `fees` + `fees_collection`
  - timetable: `class_timetable` + `academics`
  - attendance: `attendance` + `student_attendance`
  - leave: `apply_leave` + `student_attendance`
  - exams: `examinations` + `examination`
  - notices: `notice_board` + `communicate`
  - timeline: `student_timeline`
  - profile, notifications and account are always on.

## 4. Online payment flow (fees + payments modules)

1. On the fees page the payer selects lines, then "Pay online" and "Continue to payment".
2. The client calls `POST /portal/fees/checkout` with `student_id`, `line_ids`, `include_fines` and an `idempotency_key` that is new each time the dialog opens, so double clicks and retries reuse the same intent. The server computes the amount; the total shown is labelled "confirmed by the school".
3. If `redirect_url` is an http(s) URL, the client calls `window.location.assign(redirect_url)` to go to Stripe or PayPal. Other schemes are refused.
4. For Razorpay (`redirect_url = null`), `checkout.js` is loaded on demand and opened with the server's `client_params`. Its handler navigates to the return page with the three `razorpay_*` values.
5. On `/portal/fees/payment-return?ref=...`, only the whitelisted provider parameters (`session_id`, `token`, `order_id`, `razorpay_*`) are **forwarded once** to `POST /checkout/{ref}/verify`, which verifies them with the provider. The page then **polls** `GET /checkout/{ref}` every 3 s while the intent is `created` or `pending`, and shows only the server's status:
   - **succeeded:** receipt number and receipt PDF;
   - **failed or expired:** a "try again" link;
   - **still pending after 3 minutes:** polling stops with a "you don't need to pay again" message, since the webhook or reconciliation completes the payment.
   Query parameters such as `status=succeeded` are ignored (tested).
6. A provider cancel returns to `/portal/fees?cancelled=<ref>`, which shows an info banner.

Offline (bank slip): the payer selects lines, then "Upload bank slip". The dialog takes a per-line amount (0 < amount ≤ balance, exact cents math, total computed client-side as a hint), paid on, reference, bank from/to, note and the slip file (pdf or image). It sends multipart `POST /portal/fees/students/{sid}/offline-payments`. The Bank slips tab shows each slip's status, the school note and the receipt once approved.

## 5. Mocks, tests, e2e

- `src/mocks/portal-handlers.ts` covers every portal endpoint above plus `/notifications*`, with the same ownership rules (404) and staff 403 (notifications allow staff). It is registered in `src/mocks/handlers.ts`.
  - State is per mock-db instance, so it resets with `resetMockDb()`.
  - In in-page mock mode, the fee state and checkouts are also kept in `sessionStorage`, so the full-page "provider" redirect works.
  - The mock provider redirects straight back to the return page with a `session_id` that verifies.
- Unit and component tests:
  - `features/portal/utils.test.ts`: calendar grid, weekday order, exact money totals, offline validation, return-parameter whitelist, redirect-scheme check.
  - `features/portal/components/portal-pages.test.tsx`: dashboard for parent, student and switched child; forged child id; feature-disabled page; fee selection and pay dialog; the return page ignoring a forged status and succeeding after server verification; leave list; mark all notifications read.
- E2E (`e2e/portal.spec.ts`):
  - a parent logs in, switches child, opens results and a result detail, goes to fees, pays online, and reaches "Payment received";
  - a student sees the weekly timetable.

## 6. Security (legacy §9 not repeated)

- There is no identity switching by id. The child comes from `me.children` and every endpoint re-checks ownership.
- There are no admin write endpoints reachable from the portal.
- Every file is served through an ownership-checked endpoint or a short-lived signed URL (notice attachments), never by path.
- Uploads are validated by extension, sniffed content and size, stored under random names, and must belong to the same uploader to be attached.
- Toggles are enforced server-side, not only in the menu.
- Notification links and payment redirects are scheme- and path-checked. Payment outcome is never taken from query parameters.

## 7. Gaps

- **Profile self-edit:** there is no admin setting for editable student fields (legacy `student_profile_edit` / `student_edit_fields`), so the profile is read-only (`can_edit: false`). See request R1.
- **Period-mode attendance:**
  - The attendance month (attendance module) and the dashboard % count **daily** records only.
  - In `attendance_mode=period` the calendar shows no marks.
  - A portal period/subject view is not built.
- **Admit cards:** there is no admin toggle equivalent to legacy `download_admit_card`. Admit cards are available for every scheduled exam the student is assigned to, gated by `examinations`.
- **Not built:** multi-year (academic session) switching in the portal (the current year is always used), fee-lock (legacy `is_student_feature_lock`), a teacher list, homework, downloads, library, transport, hostel, online exams, chat and calendar. Their nav items stay `planned`.
- **Notification bell:** there is no bell in the portal header; the count is on the dashboard and the Notifications page. See request R4.
- **Real-backend check (dev DB `smartschool`):** these records were created through the admin APIs and left in place:
  - section `Portal-A` and class `Portal Class`;
  - student `PORTAL-E2E-1` ("Portal Tester", roll 99);
  - logins `portal-e2e-1` (student) and `pportal-e2e-1` (parent); both must change their password on first login.

  With the API on 8106, every portal endpoint returned 200 for both logins, other student ids returned 404, and an upload returned 201. The UI on 3106 rendered the dashboard, fees, attendance, exams, profile and timetable against the real API with no page errors.

## 8. Requests

- **R1 (settings/students).** Add a "student profile update" setting (enabled flag plus allowed fields) and a `PATCH /portal/students/{sid}/profile` in the students module. The UI switch is `can_edit`.
- **R2 (fees).** `ensure_fees_enabled` returns 403 `module_disabled` / `feature_disabled`, while attendance and exams use `feature_disabled` only. This is fine for the UI (both are handled) but worth unifying.
- **R3 (attendance).** `portal_month` could expose period-mode marks (per day: present periods / total) so the portal calendar works in period mode.
- **R4 (foundation, shared shell).** Add an unread-notifications bell (`GET /notifications/unread-count`, linking to `/portal/notifications`) and an "Account" entry (`/portal/account`) to `portal-shell.tsx` / `user-menu.tsx`. Components exist in `features/portal` (`useUnreadNotificationCount`).
- **R5 (foundation).** The i18n keys the portal needs are all inside `portal`. No shared-namespace additions.
- **R6 (communications).** `notices.today()` uses UTC while the dashboard uses the school timezone (`dashboard.service.school_today`). Near midnight a notice may appear or disappear a few hours off.
- **Shared-file edits made:**
  - `src/config/portal-navigation.ts`: status flips plus two new items;
  - `src/mocks/handlers.ts`: one import and one spread of `portalHandlers`.
