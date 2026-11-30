# Module report: `online_exams` and `chat` (phase 4)

Owner: online-exams/chat agent. Functional reference: `docs/22-module-examinations.md` §11 (online examination) and `docs/44-module-calendar-chat-notifications.md` §3 (chat). None of the legacy bugs listed there are ported (see "Ported vs changed").

## 1. Packages and files

| Area | Files |
|---|---|
| Backend `app/modules/online_exams/` | `models.py`, `schemas.py`, `scoring.py` (pure rules), `common.py` (clock, HTML cleaning, lookups, counters), `question_service.py` (bank, images, CSV import), `exam_service.py` (exams, items, students, publish), `grading.py` (finalize / recompute / lazy expiry), `attempt_service.py` (portal taking, staff attempts and evaluation), `results_service.py` (results, ranks, publishing, reports, CSV), `routes_admin.py`, `routes_portal.py`, `router.py`, `jobs.py` |
| Backend `app/modules/chat/` | `models.py`, `schemas.py`, `service.py`, `router.py` |
| Backend tests | `tests/modules/online_exams/` (`conftest.py`, `test_scoring.py`, `test_questions.py`, `test_exams.py`, `test_taking.py`, `test_results.py`), `tests/modules/chat/test_chat.py` |
| Frontend `src/features/online-exams/` | `schemas.ts`, `api.ts`, `utils.ts` (+ `utils.test.ts`), `components/`: `question-bank-page`, `question-form-sheet`, `online-exams-page`, `exam-form-sheet`, `exam-detail-page`, `exam-questions-panel`, `exam-students-panel`, `exam-attempts-panel` (attempt review + evaluation), `exam-results-panel`, `online-exam-reports-page`, `portal-online-exams` (list, detail, result), `take-exam-page` (+ test), `shared` |
| Frontend `src/features/chat/` | `schemas.ts`, `api.ts`, `hooks.ts` (polling, thread), `utils.ts` (+ test), `components/chat-page.tsx` (+ test), `components/chat-dialogs.tsx` |
| Routes | `/admin/online-exams`, `/admin/online-exams/[examId]`, `/admin/online-exams/questions`, `/admin/reports/online-exams`, `/admin/chat`, `/portal/online-exams`, `/portal/online-exams/[examId]`, `/portal/online-exams/[examId]/attempts/[attemptId]`, `/portal/online-exams/[examId]/result`, `/portal/chat` |
| Mocks | `src/mocks/online-exams-handlers.ts`, `src/mocks/chat-handlers.ts` |

## 2. Tables (exact names)

All are created by `create_all` in tests; **no Alembic revision** (coordinator).

| Table | Purpose |
|---|---|
| `online_exam_questions` | Question bank: `subject_id` → subjects, `class_id` → classes (optional), `question_type` (`single_choice`/`multiple_choice`/`true_false`/`descriptive`, VARCHAR+CHECK), `level` (`low`/`medium`/`high`), `question_html` (sanitised), `image_file_id` → files, `explanation_html` (sanitised), `word_limit`, `created_by_id`, soft delete. |
| `online_exam_question_options` | Options with `is_correct` and `sort_order`; true/false questions get two generated rows ("True", "False"). Plain text. |
| `online_exams` | `academic_year_id`, `title`, `instructions_html`, `starts_at`/`ends_at` (timestamptz, CHECK end > start), `duration_minutes` (> 0), `attempts_allowed` (> 0), `passing_percent` Numeric(5,2) 0..100, `negative_marking`, `shuffle_questions`, `shuffle_options`, `is_published`, `results_published_at`, soft delete. |
| `online_exam_items` | Questions in an exam: `marks` Numeric(6,2) > 0, `negative_marks` 0..marks, `sort_order`; unique (exam, question). |
| `online_exam_students` | Assigned enrollments; unique (exam, enrollment). |
| `online_exam_attempts` | `attempt_no` (unique per exam student), `status` (`in_progress`/`submitted`), `started_at`, server `deadline_at`, `submitted_at`, `auto_submitted`, `question_order` / `option_orders` (JSONB, per-attempt shuffle), stored totals (`max_score`, `objective_score`, `descriptive_score`, `negative_total`, `score`, `percentage` Numeric), `pending_evaluation`. Partial unique index: at most one `in_progress` attempt per exam student. |
| `online_exam_answers` | Unique (attempt, item): `selected_option_ids` (JSONB), `answer_text`, `attachment_file_id` → files, `marks_awarded` (signed), `is_correct`, `remark`, `evaluated_by_id`, `evaluated_at`. |
| `chat_settings` | Single row: `staff_student_enabled` (default true), `staff_parent_enabled` (default false), `portal_can_start` (default true). |
| `chat_conversations` | `kind` (`direct`/`group`), `title` (groups), `direct_key` (unique "low:high" user ids), `created_by_id`, `last_message_id`, `last_message_at`. |
| `chat_participants` | (conversation, user) unique; `last_read_message_id` (read cursor), `is_admin`. |
| `chat_messages` | `conversation_id`, `sender_id` → users, `body` (plain text), `attachment_file_id` → files; index (conversation_id, id). |

Every FK is `ON DELETE RESTRICT`; nothing cascades.

## 3. Endpoints (`/api/v1`)

### Online exams, staff (tag `online-exams`)

| Method and path | Permission |
|---|---|
| GET `/online-exam-lookups` (subjects, classes) | any of `question_bank:view`, `question_import:view`, `online_exam:view`, `online_exam_question:view` |
| GET `/online-exam-lookups/exams` (exam picker for results/reports) | any of `online_exam:view` and the four report keys |
| POST `/online-exam-uploads` (question image, validated image) | `question_bank:add` or `:edit` |
| GET `/online-exam-questions` (`subject_id`, `class_id`, `question_type`, `level`, `exclude_exam_id`, `q`, sort `created_at`/`updated_at`/`question_type`/`level`/`id`) | `question_bank:view` or `online_exam_question:view/edit` |
| POST `/online-exam-questions` · PATCH/DELETE `/online-exam-questions/{id}` · GET `/{id}` | `question_bank:add` / `:edit` / `:delete` / view |
| GET `/online-exam-questions/import-template` (CSV) · POST `/online-exam-questions/import` (multipart `file`, `subject_id`, `class_id?`, `dry_run`) | `question_import:view` / `question_import:add` |
| GET/POST `/online-exams` (`status` filter, `q`, year from `X-Academic-Year`) · GET/PATCH/DELETE `/online-exams/{id}` | `online_exam:view/add/edit/delete` (GET one: any online-exam key) |
| POST `/online-exams/{id}/publish` · `/unpublish` | `online_exam:edit` |
| GET/POST `/online-exams/{id}/items` · PATCH/DELETE `/items/{item_id}` | `online_exam_question:view` / `:edit` |
| GET/POST `/online-exams/{id}/students` (assign class-sections and/or enrollments) · DELETE `/students/{exam_student_id}` | `online_exam_student:view` / `:edit` |
| GET `/online-exams/{id}/attempts` (`status`, `class_section_id`, `pending_evaluation`, `q`) · GET `/attempts/{attempt_id}` (answers + key) | `online_exam:view` or `online_exam_student:view` |
| PUT `/online-exams/{id}/attempts/{attempt_id}/items/{item_id}/evaluation` `{marks, remark}` | `online_exam:edit` |
| GET `/online-exams/{id}/results` (`class_section_id`, `format=csv`) | `online_exam:view` |
| POST `/online-exams/{id}/results/publish` · `/results/unpublish` | `online_exam:edit` |
| GET `/online-exam-reports/exam-wise?exam_id=&class_section_id=&format=` | `online_exam_wise_report:view` |
| GET `/online-exam-reports/exams?date_from=&date_to=&format=` | `online_exams_report:view` |
| GET `/online-exam-reports/attempts?date_from=&date_to=&exam_id=&class_section_id=&status=&format=` | `online_exams_attempt_report:view` |
| GET `/online-exam-reports/ranks?exam_id=&class_section_id=&format=` | `online_exams_rank_report:view` |

### Online exams, portal (tag `portal`, `require_portal_user()`, module + feature `online_examination`, ownership via `ensure_student_access`)

| Method and path | Notes |
|---|---|
| GET `/portal/students/{sid}/online-exams` | Published exams assigned to the student: state (`upcoming`/`open`/`in_progress`/`completed`/`missed`), attempts used, `can_start`, `active_attempt_id`, result brief (published results only). Parents too. |
| GET `/portal/students/{sid}/online-exams/{exam_id}` | + instructions and the attempts list. |
| POST `.../{exam_id}/attempts` | **Students only** (parents 403 `students_only`). 201 new attempt, 200 when resuming the open one. 409 `exam_not_started` / `exam_closed` / `no_attempts_left`. Returns the paper. |
| GET `.../{exam_id}/attempts/{attempt_id}` | The paper: questions in the attempt's order, options without `is_correct`, saved answers, `deadline_at`, `remaining_seconds`. |
| PUT `.../attempts/{attempt_id}/answers/{item_id}` | Autosave, idempotent upsert (`INSERT … ON CONFLICT`). 409 `attempt_submitted` / `attempt_expired`; 422 for options of another question, two options for single choice, text on objective items, word limit (`word_limit_exceeded`), unknown or foreign attachment. |
| POST `.../attempts/{attempt_id}/attachments` | Descriptive answer file (pdf, images, doc/docx, txt) through `files.service.save_upload`, category `online_exam_answer`. |
| POST `.../attempts/{attempt_id}/submit` | Grades on the server; idempotent. Returns counts only (no score before publishing). |
| GET `.../{exam_id}/result` | 409 `results_not_published` until published; then score, %, pass, rank and the per-question review (key, chosen options, marks, remark, explanation). |

### Chat (tag `chat` for `/chat/...` with `chat:view`; tag `portal` for `/portal/chat/...` with `require_portal_user()` + `chat` feature)

Both prefixes expose: GET `/settings`, GET `/contacts?kind=staff|student|parent&q=`, GET/POST `/conversations` (POST `{user_id}` opens or reuses the 1:1 thread: 201 or 200), GET `/conversations/{id}`, GET `/conversations/{id}/messages?after_id=|before_id=&limit=` (oldest first, `Page` shape), POST `/conversations/{id}/messages` `{body, attachment_file_id?}`, POST `/conversations/{id}/read` `{last_message_id?}`, GET `/unread-count`, GET `/updates?since=<cursor>`, POST `/attachments`.
Staff only: PUT `/chat/settings` (`general_setting:edit`), POST `/chat/groups` `{title, user_ids}` (≤ 30 members).

## 4. Business rules

### Question bank
- Choice questions need 2–6 distinct options: single choice exactly one correct, multiple choice at least one. True/false takes `true_false_answer`; descriptive takes no options and an optional word limit.
- `question_html`, `explanation_html` and exam `instructions_html` go through the communications allowlist sanitiser (`communications.sanitizer.sanitize_html`); empty-after-sanitising question text is a 422.
- Images: uploaded through `/online-exam-uploads` (image kind, sniffed content) and referenced by `image_file_id` only by their uploader; served as short-lived signed URLs.
- A question used in an exam that has attempts is **locked**: its type and answer key cannot change (409 `question_locked`), wording can. Re-sending the unchanged key is not a change. A question used in any exam cannot be deleted (409 `in_use`); otherwise soft delete.
- CSV import: columns `question_type, level, question, option_a…option_f, correct, word_limit, explanation` (legacy `opt_a`, `singlechoice`, `multichoice` accepted). Every row is validated and reported with line and column; nothing is created if any row is invalid; `dry_run` validates only; ≤ 1000 rows, 2 MB, UTF-8.

### Exams
- `starts_at < ends_at`; `duration_minutes` must fit in the window (422 `duration_exceeds_window`); attempts 1..20; passing % 0..100; negative marks ≤ marks.
- Publishing requires at least one question and one assigned student (409 `exam_incomplete`).
- With attempts: questions/marks are frozen, negative marking cannot change, the exam cannot be deleted or unpublished, students with attempts cannot be unassigned (409 `exam_has_attempts` / `student_has_attempts`). With results published the exam is read-only (409 `results_published`) until results are unpublished.
- Assigning by class-section takes active enrollments of the exam's academic year; individual enrollments must belong to that year.

### Taking and grading
- The attempt is created **on start** and counts immediately; `deadline_at = min(start + duration, ends_at)`. The window start is enforced on the server.
- Ownership on every call: the student's own enrollment must be assigned to the published exam; other ids are 404.
- Writes are accepted until `deadline + 15 s` (latency grace). After that the attempt is auto-submitted (`auto_submitted = true`, `submitted_at = deadline`) by the minute cron `auto_submit_online_exam_attempts` (`jobs.py`) or lazily on the next read (portal list/detail/paper, staff attempts/results/reports, result publishing). An abandoned attempt stays visible in the attempts list/report.
- Scoring (`scoring.py`, unit-tested): single choice and true/false = full marks when right; multiple choice all-or-nothing; a **wrong** objective answer costs `negative_marks` when negative marking is on; an **unanswered** question costs nothing; descriptive = staff marks 0..max, an empty descriptive answer is 0 automatically. Attempt score = objective + descriptive − negative, floored at 0; percentage two decimals, half-up; pass = % ≥ passing %.
- Evaluation: only submitted attempts, only answered descriptive items (409 `not_descriptive` / `nothing_to_evaluate` / `attempt_in_progress`), marks ≤ item marks (422); totals are recomputed.
- Student result = best fully evaluated submitted attempt (highest score; earlier wins a tie). Status `in_progress` while an attempt is open, `pending_evaluation` while any descriptive answer waits. Ranks: competition ranking (1, 1, 3) over the whole exam (the class-section filter only filters rows).
- Publishing results: after `ends_at` (409 `exam_not_finished`), nothing in progress (409 `attempts_in_progress`), nothing to evaluate (409 `evaluation_pending`). It sends `exam_result_published` through `notify_safely` (dedupe `online_exam_result:{exam}:{student}`, link `/portal/online-exams`).

### Chat
- Participants are login accounts (`users.id`); parents chat as themselves.
- Staff ↔ staff always (the other staff account needs `chat:view`); staff ↔ student when `staff_student_enabled`, staff ↔ parent when `staff_parent_enabled`, and the student/parent panel must have the `chat` feature on; student ↔ student, parent ↔ parent and student ↔ parent never. Students/parents may start a conversation with staff only when `portal_can_start`. The `chat` module toggle gates both APIs (403 `module_disabled` / `feature_disabled`).
- Participant check on every read and write (404 otherwise, so ids reveal nothing). The sender is always the caller and timestamps are the server's.
- Writes re-check the pair: when a setting is switched off later, the thread stays readable but becomes read-only (`can_send = false`, 403 `chat_not_allowed`).
- Bodies are plain text (≤ 4000), stored as typed; the UI renders them as React text (no `dangerouslySetInnerHTML`; covered by a test). Attachments go through `save_upload` (pdf, images, office files, txt; category `chat_attachment`) and only the uploader can send them.
- Unread = messages newer than my read cursor sent by somebody else. Read receipts move the cursor forward only and, like notice read receipts, are not audited; conversation/group creation, messages (without the body) and settings changes are audited.
- **Delivery: short polling, documented choice.** `GET …/updates?since=<cursor>` is one indexed query and returns only conversations with newer messages plus the unread total. The client polls every 5 s, backs off ×1.5 while idle up to 30 s, resets on activity and polls at 30 s in hidden tabs (`features/chat/hooks.ts`). SSE was not chosen: it would hold a worker and a DB-polling loop per open tab without adding dependencies, and short polling works behind every proxy.

## 5. Ported vs deliberately changed (legacy bugs not ported)

| Legacy (docs/22 §11, docs/44 §3) | Here |
|---|---|
| Attempt counted when the form opens; no ownership, time or attempt checks on submit; a re-attempt appends answers | Attempt created and counted on start with a server deadline; every call checks ownership, window, attempt limit and deadline; answers unique per (attempt, question) |
| Negative marks charged for unanswered questions; integer-truncated dense ranks | Never for unanswered; Decimal scores; competition ranks |
| Unvalidated descriptive uploads in `uploads/` (RCE risk) | Validated by extension + sniffed content + size, random names, signed URLs |
| Question HTML stored without cleaning (stored XSS); CSV import without validation; `bulkdelete`/`add`/`delete` without RBAC | Allowlist sanitiser; validated import with a report; every endpoint has a permission |
| Exam notifications only when editing an existing exam | Result notification on publishing results (deduplicated) |
| Quiz mode (results immediately) and `auto_publish_date` | Not ported: results show only after an explicit publish (scope rule) |
| Chat: no participant check (read/write any conversation), sender spoofing via `chat_to_user`, client timestamps, SQL injection, unescaped output, 2 s polling with leaking timers | Participant check everywhere (404), sender from the session, server timestamps, ORM queries, React-escaped text, 5–30 s polling with back-off and visibility handling |
| Parents chat as the selected child | Parents have their own identity |
| No groups, no attachments | Small staff-created groups (≤ 30), validated attachments |

## 6. Edits outside my packages

- `apps/frontend/src/config/navigation.ts`: `online_exams`, `question_bank`, `chat`, `report_online_examinations` → `ready`.
- `apps/frontend/src/config/portal-navigation.ts`: `online_exams` → `ready`; **added** a `chat` item (`/portal/chat`, icon `MessagesSquare`, module `chat`, feature `chat`).
- `apps/frontend/src/messages/en.json`: new namespaces `onlineExams` and `chat`; **one key in the shared `portal` namespace**: `portal.nav.chat` (label of the new portal item).
- `apps/frontend/src/mocks/handlers.ts`: imports and spreads `onlineExamsHandlers` and `chatHandlers`.
- No edits to other modules' Python code. Reused public helpers only: `communications.sanitizer.sanitize_html/strip_tags`, `communications.notify.notify_safely/notification_hook`, `communications.recipients.student_recipients`, `files.service.save_upload/signed_url`, `portal.service.ensure_feature`, `settings.service.effective_modules/effective_portal`, `core.deps.effective_permissions`. Frontend reuses `features/communications/.../RichTextField`, `features/attendance/.../OptionSelect`, `features/academics/api.useAllClassSections`, `features/portal/components/portal-section` and `shared.SimplePager`.

## 7. Checks

- Backend: `ruff check` and `ruff format --check` clean on my packages and tests; `pytest tests/modules/online_exams tests/modules/chat` (see the reply for counts); full `pytest` run once (failures, if any, were in other agents' in-progress modules).
- Frontend: `eslint` and `prettier --check` clean on my files; `tsc --noEmit` has no errors in my files (remaining errors were in another agent's in-progress `hostel` routes); Vitest for my features (pure utils, chat workspace incl. escaping, exam taking incl. autosave/submit).

## 8. Remaining gaps

- No "quiz" mode and no `auto_publish_date` (results always need an explicit publish).
- No per-option images (only one image per question) and no question categories/tags beyond subject/class/level.
- Teachers are not restricted to their own questions/classes (legacy `my_question` / class-teacher filter); RBAC only.
- The exam window is entered in the browser's time zone (`datetime-local`), not the school's time zone setting.
- Chat: no message edit/delete, no typing indicator, no group membership management after creation, no push/email notification for new messages; contacts list every allowed staff/student/parent (no class-based narrowing).
- Ranks are across the whole exam; a per-class-section rank is not offered.
- Mypy (not required for modules) still reports SQLAlchemy 2.1 `Select[...]` generic mismatches in a few signatures, like other modules.

## 9. Requests

- **R1 (coordinator):** Alembic revision for the 11 tables above.
- **R2 (communications owner, optional):** dedicated events `online_exam_published` and `chat_message_received` if schools want exam-availability and new-message emails; today only `exam_result_published` is reused for online-exam results.
- **R3 (foundation, optional):** a `datetime` form field that uses the school's time zone, to replace `datetime-local` in the exam form.
