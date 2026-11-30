# Homework, lesson plan & syllabus, download center (module report)

Phase 4. Backend packages: `app/modules/homework`, `app/modules/lesson_plan`, `app/modules/downloads`. Frontend features: `src/features/homework`, `src/features/lesson-plan`, `src/features/downloads`. Legacy reference: docs/23 §1–4, docs/50, docs/63 §7/§9, fixes/02 (PUB-03, PORTAL-IDOR/UP), fixes/04 (ACA-09, ACA-27, ACA-29).

## 1. Tables (new)

| Table | Purpose |
|---|---|
| `homework_assignments` | Homework: year, class-section, subject, subject group (nullable), teacher (`staff_id`), title, sanitised HTML description, `assign_date`, `due_date` (CHECK ≥ assign), `max_marks` Numeric(6,2) (CHECK > 0, nullable = unmarked), `allow_resubmission`, `allow_late_submission`, `created_by_id`. Soft delete. |
| `homework_attachments` | Homework ↔ file (unique pair). |
| `homework_submissions` | One per (homework, student), unique. Message, `submitted_at`, `is_late`, `revision`, `submitted_by_id` (student or parent login), `enrollment_id`. |
| `homework_submission_files` | Submission ↔ file (unique pair). |
| `homework_evaluations` | One per (homework, student), unique: status `completed/incomplete`, marks Numeric(6,2) (CHECK ≥ 0), grade, remarks, `evaluated_on`, `evaluated_by_id`. |
| `homework_daily_assignments` | Student daily work: year, class-section, enrollment, student, subject, title, plain-text description, `assignment_date`, `attachment_file_id`, status `submitted/evaluated`, remark, `evaluated_by_id/at`. Soft delete. |
| `lesson_plan_lessons` | Lesson per (year, class-section, subject); name unique per scope (case-insensitive, live rows); `sort_order`, `subject_group_id`. Soft delete. |
| `lesson_plan_topics` | Topic of a lesson; name unique per lesson; `completed_on` (set = completed), `completed_by_id`. Soft delete. |
| `lesson_plan_entries` | Plan (legacy `subject_syllabus`): topic, lesson, class-section, subject, year, teacher, optional `timetable_entry_id` (FK `timetable_entries`), `plan_date`, `time_from < time_to` (CHECK), sub-topic, five sanitised rich-text fields, allowlisted `lecture_video_url`. Soft delete. |
| `lesson_plan_entry_attachments` | Entry ↔ file. |
| `lesson_plan_comments` | Comment thread: author user, `author_kind staff/student/parent`, `student_id` (portal), plain text. Soft delete. |
| `downloads_content_types` | Name unique (case-insensitive), description, active. Soft delete. |
| `downloads_contents` | Title, type, description, **either** `file_id` (unique) **or** `external_url` (CHECK). Soft delete. |
| `downloads_shares` | Title, sanitised description, `share_date`, `valid_until` (CHECK ≥ share date), `public_token_hash` (SHA-256, unique), `public_expires_at`. Soft delete. |
| `downloads_share_contents` | Share ↔ content (unique). |
| `downloads_share_audiences` | Kind `all_students / all_parents / role / class_section / student` + matching target column (CHECK target matches kind). |
| `downloads_video_tutorials` | Title, provider `youtube/vimeo`, video id, canonical URL, sanitised description. Soft delete. |
| `downloads_video_class_sections` | Video ↔ class-section (unique). |

All FKs `ON DELETE RESTRICT`; `id` identity, `created_at/updated_at`. No Alembic revision (coordinator).

## 2. Endpoints (`/api/v1`)

### Homework
| Method & path | Permission |
|---|---|
| `GET /homework/subject-options?class_section_id=` | any of homework V/A/E, `daily_assignment:view`, `homework_evaluation_report:view` |
| `GET /homework/staff-options` | same lookup set (teacher picker) |
| `POST /homework/attachments` (multipart) | `homework:add` or `:edit` |
| `GET /homework` (filters class_section_id, subject_id, staff_id, state open/closed, q; year-scoped) / `POST` | `homework:view` / `:add` (notifies `homework_assigned`) |
| `GET /homework/{id}` | `homework:view` or `homework_evaluation:view` |
| `PATCH /homework/{id}` / `DELETE` | `homework:edit` / `:delete` |
| `GET /homework/{id}/attachments/{file_id}` | view or evaluation view |
| `GET /homework/{id}/submissions` (roster: state pending/submitted/late/evaluated, q) | view or evaluation view |
| `GET /homework/{id}/submissions/{sub}/files/{file}` | view or evaluation view |
| `PUT /homework/{id}/evaluations` (bulk upsert) | `homework_evaluation:add` |
| `GET /homework/reports/evaluation[?format=csv]` · `GET /homework/reports/evaluation/{id}[?format=csv]` | `homework_evaluation_report:view` |
| `GET /daily-assignments` · `GET /daily-assignments/{id}` · `GET …/{id}/attachment` | `daily_assignment:view` |
| `PUT /daily-assignments/{id}/evaluation` | `daily_assignment:edit` |
| Portal `GET /portal/students/{sid}/homework`, `GET …/homework/{hid}`, `PUT …/homework/{hid}/submission`, `GET …/homework/{hid}/attachments/{f}`, `GET …/homework/{hid}/submission/files/{f}`, `GET …/homework-subjects`, `GET/POST …/daily-assignments`, `PATCH/DELETE …/daily-assignments/{id}`, `GET …/daily-assignments/{id}/attachment` | portal user + ownership + `homework` module/feature |

### Lesson plan (`/lesson-plan`)
| Method & path | Permission |
|---|---|
| `GET subject-options`, `GET staff-options`, `GET periods?class_section_id|staff_id&date=` | lookup sets of lesson/topic/plan/report keys |
| `GET/POST lessons`, `GET/PATCH/DELETE lessons/{id}` | `lesson` VAED (POST creates several names) |
| `GET/POST topics`, `GET/PATCH/DELETE topics/{id}` | `topic` VAED |
| `PUT topics/{id}/status` (`completed_on` or null) · `GET syllabus-status?class_section_id=` | `syllabus_status:edit` / `:view` |
| `POST entries/attachments` | `lesson_plan:add` or `:edit` |
| `GET/POST entries`, `GET/PATCH entries/{id}`, `DELETE entries/{id}`, `GET entries/{id}/attachments/{f}` | `lesson_plan` V/A/E; **delete uses `lesson_plan:edit`** (no delete key in the catalog) |
| `GET/POST entries/{id}/comments`, `DELETE comments/{id}` | `lesson_plan_comment` V/A/D |
| `GET copy/years`, `POST copy/preview` / `POST copy` | `copy_old_lesson:view` / `:add` |
| `GET reports/syllabus-status?class_section_id=[&detail=topics&format=csv]` | `syllabus_status_report:view` |
| `GET reports/teacher-syllabus-status[?format=csv]` | `teacher_syllabus_status_report:view` |
| Portal `GET /portal/students/{sid}/lesson-plan` (default this week), `GET …/lesson-plan/{id}`, `GET …/{id}/attachments/{f}`, `POST …/{id}/comments`, `DELETE …/{id}/comments/{cid}` (own only) | feature `lesson_plan` |
| Portal `GET /portal/students/{sid}/syllabus-status` (null when not enrolled) | feature `syllabus_status` |

### Download center (`/downloads`)
| Method & path | Permission |
|---|---|
| `GET content-types` | `content_type:view` or `content:view/add`; POST/PATCH/DELETE `content_type` A/E/D |
| `POST uploads` · `GET contents` · `POST contents` · `GET contents/{id}` · `DELETE contents/{id}` · `GET contents/{id}/download` | `content` A / V-or-A / A / V / D / V-or-`content_share:view` |
| `GET audience-options/roles`, `GET audience-options/students` | `content:add` |
| `GET/POST shares`, `GET shares/{id}`, `DELETE shares/{id}`, `GET shares/{id}/contents/{c}/download` | list/download `content_share:view`, create `content:add`, delete `content_share:delete` |
| `POST/DELETE shares/{id}/public-link` | `content:add` |
| `GET shared-with-me`, `GET shared-with-me/{share}/contents/{c}/download` | any staff user (`require_staff_user`, like `/class-sections`) |
| `GET/POST videos`, `GET/PATCH/DELETE videos/{id}` | `video_tutorial` VAED |
| `GET /public/downloads/shares/{token}`, `GET …/{token}/contents/{c}/download` | anonymous by design (token) |
| Portal `GET /portal/students/{sid}/downloads`, `GET …/downloads/{share}/contents/{c}/download`, `GET …/videos` | feature `download_center` |

## 3. Business rules

- **Homework:** due ≥ assign date, both inside the academic year; the subject must be taught in the class-section (its subject group for the year, else any active subject); description sanitised (allowlist), refused if empty after cleaning; teacher defaults to the creator's staff record. Attachments must be uploads of the `homework_attachment` category made by the actor. Class/subject cannot change once students handed in (409 `homework_has_submissions`); delete refused with submissions/evaluations (409 `in_use`); lowering `max_marks` below awarded marks is a 422.
- **Submission (portal):** visible from the assign date to students of the class-section in the homework's year. Before/at due date: first submission, or resubmission when allowed (revision++, files replaced). After due date: only a first submission when late submissions are allowed, flagged `is_late`. Never after evaluation (409 `homework_already_evaluated`; `submission_closed`, `resubmission_not_allowed`). Text or ≥1 file required; ≤5 files, each a `POST /portal/uploads` file by the same user and not attached elsewhere. Parents may submit for the child (recorded in `submitted_by_id`).
- **Evaluation:** bulk upsert per student; marks 0..max_marks, refused when the homework is unmarked; only roster students (or students who submitted); evaluation date between assign date and today. Stats: roster = active/promoted enrollments; pending = roster minus students with a submission or evaluation. Rates = part/whole×100, 2 dp half-up (unit-tested).
- **Daily assignments:** subject taught in the student's class-section, date ≤ today inside the year, attachment is the caller's portal upload; editable/deletable until evaluated (409 `daily_assignment_evaluated`); staff remark sets status `evaluated`.
- **Notification:** `homework_assigned` via `notify_safely()` after commit (students + guardians of the class-section, dedupe `homework_assigned:{id}`, link `/portal/homework`); not re-sent on edits/evaluation (legacy quirk #8).
- **Lessons/topics:** bulk create by names (duplicates 409 `name_taken`); a lesson with topics / a topic with plans cannot be deleted (409). Syllabus status = topic `completed_on` (≤ today, inside the year; null = pending); % per lesson/subject.
- **Plan entries:** date inside the lesson's year; optional timetable period of the same class-section/year whose weekday matches the date (gives default times and teacher), else times required; teacher precedence explicit → period → actor. All rich-text fields sanitised (legacy stored XSS fixed); lecture video must be YouTube/Vimeo. Delete refused while comments exist; deleting releases the timetable link.
- **Copy old lessons:** preview first; target = selected year; lessons matched by name (case-insensitive), missing topics merged; idempotent (second run creates nothing); same source and target refused; completion dates/plans not copied.
- **Download center:** content is a validated upload (by the actor, unused) or an http(s) link; content in a live share cannot be deleted. Share = 1..50 contents, 1..100 audiences, date window. Portal visibility: live share targeting all students (student login) / all parents (parent login), the child's class-section in the year, or the child; every download re-checks the same rule (legacy did not). Staff see role-targeted live shares in "Shared with me".
- **Public links:** random 256-bit token per share, returned once, stored only as SHA-256; mandatory expiry ≤ 365 days; regenerate replaces, revoke/delete removes. Public endpoint checks hash, link expiry, share window, not deleted, module enabled; 404 for every failure (legacy static AES key + no public check fixed).
- **Videos:** URL parsed against an allowlist (youtube.com/youtu.be/youtube-nocookie, vimeo/player.vimeo; https/http only, no credentials/odd ports, strict id formats); canonical URL, embed (`youtube-nocookie`, `player.vimeo.com`) and thumbnail derived server-side; no oEmbed/thumbnail download; ≥1 class-section.

## 4. Ported vs changed

| Legacy | Rewrite |
|---|---|
| Submission after due date / after evaluation; overwrite | Due-date rules, late flag, resubmission toggle, frozen after evaluation |
| `create()` used for edits with `can_add` only | `homework:edit` for PATCH |
| Evaluation notification re-sent on every save | Only `homework_assigned` once on creation |
| Raw `$_POST` rich text in plans | Allowlist sanitiser everywhere; daily/comments plain text |
| `changeTopicStatus`/`topic_completedate` without RBAC; `0000-00-00` | `syllabus_status:edit`; nullable date |
| Public share: static key token, any share id | Per-share random hashed expiring token, public flag implied by token |
| Portal content/download without audience check; forum delete any message | Audience checked on every download; only own comments deletable |
| Video tutorials YouTube-only via oEmbed + thumbnail download | YouTube + Vimeo allowlist, embed derived, nothing fetched |
| Subject/subject-group delete cascaded homework/lessons | RESTRICT FKs → academics refuses the delete |

## 5. Edits outside my packages

- `app/modules/academics/service.py`: added read-only public helpers `offered_subjects`, `get_timetable_entry`, `class_timetable_entries`, `staff_timetable_entries` (appended, no signature changes).
- Reused existing public functions: `portal.service.ensure_feature`, `portal POST /portal/uploads`, `communications.sanitizer.sanitize_html`, `notify_safely`/`student_recipients`/`enrolled_student_ids`, `academics_service.list_staff_options`, `files.service.save_upload/file_response`, `dashboard.service.school_today`, `users.repository.full_names`.
- Frontend shared files: `config/navigation.ts` (13 items → ready), `config/portal-navigation.ts` (homework, downloads → ready; **added** `lesson_plan` item, feature `null` so a school with only `syllabus_status` on still gets it), `messages/en.json` (namespaces `homework`, `lessonPlan`, `downloads` + key `portal.nav.lesson_plan`), `mocks/handlers.ts` (3 imports + 3 spreads).
- New public route `src/app/share/layout.tsx` + `share/[token]/page.tsx` (public share link page; not in the listed ownership, nobody else owns it).
- Note: I once ran `prettier --write src/features` (all features); prettier is idempotent, so already-formatted files of other agents are unchanged, but in-progress unformatted files of others may have been reformatted (whitespace only).

## 6. Frontend

Routes: `/admin/homework`, `/admin/homework/daily-assignments`, `/admin/reports/homework`, `/admin/lesson-plan`, `/admin/lesson-plan/{lessons,topics,syllabus-status,copy}`, `/admin/reports/lesson-plan`, `/admin/downloads/{content,shared,content-types,videos}`, `/portal/homework` (homework + daily tabs, submit dialog), `/portal/lesson-plan` (week view + comments, syllabus tab), `/portal/downloads` (shared content + videos), `/share/[token]`. MSW mocks: `mocks/{homework,lesson-plan,downloads}-handlers.ts`. Vitest: `features/{homework,lesson-plan,downloads}/schemas.test.ts`, `features/downloads/components/public-share-page.test.tsx`.

## 7. Checks

- Backend: `ruff check` / `ruff format --check` clean on my packages; `pytest tests/modules/{homework,lesson_plan,downloads}` → 67 passed (video URL unit tests, rate unit tests, every endpoint: happy path, 403, 422, 409, portal ownership/feature toggles).
- Frontend: `npm run lint` and `npm run typecheck` clean; `npm run test` 221/223 — the 2 failures are timeouts in other agents' tests (certificates, communications audience builder) under full-suite load; they pass when run alone.

## 8. Gaps

- Teachers are not restricted to their own classes (same as the rest of the rewrite).
- No dashboard widget (no catalog widget key for homework); no reminder job for due homework.
- Homework report has no subject-group filter; daily-assignment report is the filterable list + CSV export of the table.
- Public share endpoints are not rate-limited (256-bit tokens make enumeration infeasible).
- Lesson-plan video is a link only (no uploaded lecture video file); legacy `presentation` attachment files are covered by multi-attachments.
- Mocks cover the main lists/flows only.

## 9. Requests

1. Alembic revision for the 18 tables in §1.
2. Optional catalog key `lesson_plan:delete` (today delete needs `lesson_plan:edit`).
3. Optional shared `validation.invalid_url` / `invalid_video_url` keys (the download forms pass translated messages from the `downloads` namespace instead).
4. No new dependencies.
