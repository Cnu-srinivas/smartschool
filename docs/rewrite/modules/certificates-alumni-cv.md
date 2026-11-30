# Module report: certificates and ID cards, alumni, student CV

Phase 4 agent. The backend packages are `app/modules/certificates`, `app/modules/alumni` and `app/modules/student_cv`; their tests are in `tests/modules/{certificates,alumni,student_cv}`. The frontend features are `src/features/certificates`, `src/features/alumni` and `src/features/student-cv`, with the mocks in `src/mocks/certificates-handlers.ts`.

The legacy reference is docs/23 §5–§9 and §10 (quirks), docs/40 (staff ID cards), docs/63 (alumni report), and fixes ACA-28, ACA-29 and ACA-30 plus fixes/02 §4 (the password placeholder).

## Package layout

| File | Purpose |
|---|---|
| `certificates/placeholders.py` | The whitelisted placeholder registry, save-time validation (AST allowlist) and sandboxed rendering with autoescape. |
| `certificates/barcode.py` | Code 128 (code sets B and C) rendered as SVG, in pure Python. |
| `certificates/people.py` | Read-only student and staff lookups for printing (enrollment of the year, primary guardian), plus the student and staff pickers. |
| `certificates/rendering.py` | PDF helpers shared by all three packages: images as `data:` URIs, school branding, school date format, a 503 fallback, and PDF/CSV responses. |
| `certificates/service.py` | Certificate templates, issuing with gap-free serials, the register, revoke, re-print and verification. |
| `certificates/id_cards.py` | Student and staff ID card templates, and A4 card sheets. |
| `certificates/templates/pdf/certificates/` | `certificate.html` (one page per student) and `id_cards.html`. |
| `alumni/service.py` | Alumni derived from enrollments, alumni profiles, the photo, filters, and the report CSV. |
| `alumni/events_service.py` | Alumni events, their photos, and notifications. |
| `student_cv/service.py` | CV settings, CV data, PDFs and the portal. |
| `student_cv/templates/pdf/student_cv/cv.html` | The CV PDF template. |

## Tables

All are new. Every FK is `ON DELETE RESTRICT`. Each table has an `id` identity column plus `created_at` and `updated_at`. No Alembic revision was added, so the coordinator must generate one.

| Table | Purpose |
|---|---|
| `certificate_templates` | `name` is unique (case-insensitive) among non-deleted rows. The other columns are `page_size` (a4/a5/letter), `orientation`, `header_html`, `body_html`, `footer_html` (sanitised Jinja source), `serial_prefix`, `show_photo`, `show_logo`, `signature_label`, `background_file_id` and `signature_file_id` (→ files), and `is_active`. Templates are soft deleted. **`lower(serial_prefix)` is unique across all rows, including deleted ones.** |
| `certificate_serial_counters` | `(template_id, year)` is unique, with `last_number` CHECK ≥ 0. The row is locked `FOR UPDATE` while numbers are issued. |
| `certificate_issues` | The register. It holds `template_id`, `student_id` and `academic_year_id`, plus `serial_year` and `serial_number`; `(template_id, serial_year, serial_number)` is unique and the number is CHECK > 0. `serial_no` is unique. The row also stores `verification_code` (8 characters), `issued_on`, `issued_by_id`, the status (`issued`/`revoked`), `revoked_at`, `revoked_by_id` and `revoke_reason`. `data` is a JSONB snapshot of the printed placeholder values and the rendered sanitised HTML. Rows are never deleted. |
| `id_card_templates` | `kind` is `student` or `staff`, and `(kind, lower(name))` is unique among non-deleted rows. The other columns are `title`, `layout` (horizontal/vertical), `school_name` and `school_address` (overrides), three hex colours, `fields` (a JSONB list of whitelisted keys), `show_photo`, `show_logo`, `show_barcode`, `valid_until`, `signature_label`, `logo_file_id`, `signature_file_id`, `background_file_id` and `is_active`. Soft delete. |
| `alumni_profiles` | One row per student (`student_id` unique). It holds `current_email`, `current_phone`, `occupation`, `organisation`, `address`, `notes`, `photo_file_id` and `updated_by_id`. |
| `alumni_events` | `title`, `event_date`, `end_date` (CHECK ≥ `event_date`), `venue` and `description_html` (sanitised). `pass_out_year_id` (→ academic_years) and `class_id` (→ classes) are both optional; when both are null the event is for every alumnus. Also `is_active`, `notification_round`, `notified_at` and `created_by_id`. Soft delete. |
| `alumni_event_photos` | `event_id`, `file_id` and `caption`. |
| `student_cvs` | One row per student (`student_id` unique). It holds `objective` and the JSONB lists `education`, `experience`, `skills`, `achievements`, `languages`, `hobbies` and `references` (bounded and validated by Pydantic), plus `updated_by_id`. |

The CV settings are stored in `school_settings.extra["student_cv"]`, the same way HR keeps its settings, so they need no table.

## Endpoints (`/api/v1`)

Every list returns `Page[T]` and every mutation is audited. PDFs are sent as `Content-Disposition: attachment`. When WeasyPrint or Pango is missing, every PDF endpoint answers **503 `pdf_unavailable`**.

### Certificates (`student_certificate` VAED, `generate_certificate` V)

| Method and path | Permission | Notes |
|---|---|---|
| `GET /certificate-templates` | `student_certificate:view` or `generate_certificate:view` | Filters: `is_active` and `q`. Sort: `name`, `created_at` or `id`. Each item includes `issued_count` and signed image URLs. |
| `POST /certificate-templates` | `student_certificate:add` | The HTML is sanitised, then its placeholders are validated (422 `unknown_placeholders`, `unsupported_template_syntax` or `template_syntax_error`, with `details.field`). 409 `name_taken` or `serial_prefix_taken`. |
| `GET` / `PATCH` / `DELETE /certificate-templates/{id}` | view / edit / delete | PATCH gives 409 `serial_prefix_locked` once anything was issued. DELETE gives 409 `in_use` once anything was issued; otherwise it soft-deletes. |
| `PUT` / `DELETE /certificate-templates/{id}/images/{background\|signature}` | edit | Multipart image upload through `files.save_upload` (checks extension, sniffed type and size). |
| `POST /certificate-templates/preview` | `student_certificate` view, add or edit | Renders unsaved text with sample data. Returns `{header_html, body_html, footer_html, document}`, where `document` is the full HTML page shown in a `sandbox=""` iframe. Nothing is stored. |
| `GET /certificate-templates/{id}/preview.pdf` | view | A PDF with sample data and a `PREFIX-PREVIEW` serial. |
| `GET /certificates/placeholders` | `student_certificate` view, add or edit | The registry: key, label and sample. |
| `GET /certificates/student-options` | `generate_certificate:view` or `generate_id_card:view` | Students of the selected academic year. Filters: `class_section_id` and `q`. Sort: `admission_no`, `name` or `roll_no`. Includes students who have left. |
| `POST /certificates/generate` | `generate_certificate:view` | Body: `{template_id, student_ids[1..200], issued_on?}`. Returns one combined PDF with a page per student and records one `certificate_issues` row each. Inactive templates give 422 `template_inactive`, unknown students give 422. |
| `GET /certificates/issued` | `student_certificate:view` or `generate_certificate:view` | Filters: `template_id`, `student_id`, `status` and `q` (serial, admission no. or name). Sort: `serial_no`, `issued_on` or `created_at`. |
| `GET /certificates/issued/{id}` | same | |
| `GET /certificates/issued/{id}/pdf` | same | Re-prints from the stored snapshot with the same serial. A revoked certificate is printed with a "REVOKED" mark. |
| `POST /certificates/issued/{id}/revoke` | `student_certificate:edit` | Body: `{reason}`. Revoking twice gives 409 `already_revoked`. |
| `GET /certificates/verify?serial_no=` | `student_certificate:view` or `generate_certificate:view` | Staff lookup. The serial is case-insensitive. |
| `POST /public/certificates/verify` | **public** | See the verification rules below. |

### ID cards (`student_id_card` VAED, `generate_id_card` V, `staff_id_card` VAED, `generate_staff_id_card` V)

| Method and path | Permission | Notes |
|---|---|---|
| `GET /id-cards/fields` | any of the four keys | The whitelisted field registry for each kind. |
| `GET` / `POST /id-cards/{student\|staff}-templates` | `<kind>_id_card` view (or the matching generate key) / add | Unknown fields give 422 `unknown_fields`. Colours must be `#RRGGBB`. |
| `GET` / `PATCH` / `DELETE /id-cards/{kind}-templates/{id}` | view / edit / delete | A template of the other kind gives 404. |
| `PUT` / `DELETE /id-cards/{kind}-templates/{id}/images/{logo\|signature\|background}` | edit | |
| `GET /id-cards/{kind}-templates/{id}/preview.pdf` | view | Sample data. |
| `GET /id-cards/staff-options` | `generate_staff_id_card:view` | Filters: `department_id`, `designation_id`, `include_inactive` and `q`. |
| `POST /id-cards/students/generate` | `generate_id_card:view` | Body: `{template_id, student_ids[1..200]}`. Uses the selected year's enrollment. Returns A4 sheets. |
| `POST /id-cards/staff/generate` | `generate_staff_id_card:view` | Body: `{template_id, staff_ids[1..200]}`. |

The existing HR endpoint `GET /staff/{id}/id-card` (data only) is left unchanged.

### Alumni (`alumni` VAED, `alumni_event` VAED, `alumni_report` V)

| Method and path | Permission | Notes |
|---|---|---|
| `GET /alumni` | `alumni:view` | Filters: `pass_out_year_id`, `class_id`, `class_section_id`, `status` (alumni/left) and `q` (name, admission no., email, occupation, organisation). Sort: `name`, `admission_no`, `pass_out_year` or `class_name`. |
| `GET /alumni/filters` | `alumni`, `alumni_report` or `alumni_event` view | The pass-out years and classes that actually have alumni. |
| `GET /alumni/report` | `alumni_report:view` | Same rows and filters as `GET /alumni`. |
| `GET /alumni/report/export` | `alumni_report:view` | A CSV of every matching row, up to 5000, in UTF-8 with a BOM. Formula prefixes (`= + - @`) are neutralised. |
| `GET` / `POST /alumni/events`, `GET` / `PATCH` / `DELETE /alumni/events/{id}` | `alumni_event` V/A/V/E/D | Filters: `when` (upcoming/past) and `q`. The description is sanitised. Unknown years or classes give 422. |
| `POST /alumni/events/{id}/photos`, `DELETE /alumni/events/{id}/photos/{photo_id}` | `alumni_event:edit` | Multipart `file` plus an optional `caption`. At most 20 photos per event. |
| `POST /alumni/events/{id}/notify` | `alumni_event:edit` | Body: `{channels: ["email","sms"], resend?}`. Returns `{recipients, queued, skipped, failed, duplicates, channels}`. An inactive event gives 422 `event_inactive`. |
| `GET /alumni/{student_id}` | `alumni:view` or `alumni_report:view` | 404 unless the student is an alumnus. |
| `PUT /alumni/{student_id}/profile` | `alumni:add` or `alumni:edit` | Upserts the profile. |
| `DELETE /alumni/{student_id}/profile` | `alumni:delete` | Removes only the profile extras. |
| `POST` / `DELETE /alumni/{student_id}/photo` | `alumni:edit` | |

### Student CV (`cv_build` VAD, `cv_download` V, `cv_setting` VE)

| Method and path | Permission | Notes |
|---|---|---|
| `GET /student-cv/settings` | any CV key | Returns `{sections[], show_photo, show_contact, show_guardian, portal_edit, portal_download}`. |
| `PUT /student-cv/settings` | `cv_setting:edit` | Unknown sections give 422. |
| `GET /student-cv/students` | `cv_build:view` or `cv_download:view` | Students of the selected year with `has_cv`. Filters: `class_section_id`, `has_cv` and `q`. Sort: `name`, `admission_no`, `roll_no` or `cv_updated_at`. |
| `GET /student-cv/students/{id}` | `cv_build:view` or `cv_download:view` | Returns an empty CV (`exists: false`) when nothing has been saved. |
| `PUT /student-cv/students/{id}` | `cv_build:add` | Replaces the whole CV. Each list holds at most 20 items and every field has a length limit. Extra keys give 422. |
| `DELETE /student-cv/students/{id}` | `cv_build:delete` | |
| `GET /student-cv/students/{id}/pdf` | `cv_download:view` | |
| `POST /student-cv/download` | `cv_download:view` | Body: `{student_ids[1..100]}`. Returns one PDF with each CV on its own page. |
| `GET /portal/students/{id}/cv` | portal user, ownership checked | Returns `{cv, sections, can_edit, can_download}`. Gives 403 `feature_disabled` when the `student_cv` module is off, or when neither `portal_edit` nor `portal_download` is set. |
| `PUT /portal/students/{id}/cv` | portal user, ownership checked | Only for students, and only with `portal_edit`. Otherwise 403 `cv_edit_disabled`; parents are always read-only. |
| `GET /portal/students/{id}/cv/pdf` | portal user, ownership checked | Requires `portal_download`, otherwise 403 `cv_download_disabled`. |

## Business rules

**Placeholders (fixes ACA-30 and fixes/02 §4)**
- The registry in `placeholders.PLACEHOLDERS` is the only source of print values. It holds:
  - the `student.*` fields: name parts, admission no., roll no., class, section, class-section, date of birth, gender, admission date, blood group, religion, email, phone, both addresses, and father, mother and guardian name/relation/phone;
  - `academic_year.name`;
  - the `school.*` fields;
  - the `certificate.*` fields: title, serial_no, issued_on and verification_code;
  - `today`.
- The render context is built from that list alone, so no template can reach a password, token, bank or custom-field column.
- **On save:** the HTML goes through the allowlist sanitiser, then the Jinja AST is checked. Only output, `{% if %}`/`else`, literals, comparisons, `and`/`or`/`not`, `{{ ns.field }}` and the filters `upper`, `lower`, `title`, `capitalize`, `trim` and `default` (literal arguments only) are allowed. Loops, `set`, macros, includes, calls, item access, dunders and `|safe` are refused.
- **On render:** a `SandboxedEnvironment` with autoescape runs the template, the output is sanitised again, and blank values render as "" (never the literal tag).

**Serial numbers**
- Serials have the form `PREFIX-YYYY-NNNNN`, numbered per template and per **calendar year of the issue date**.
- Numbers are allocated by `allocate_numbers()`: `INSERT … ON CONFLICT DO NOTHING`, then `SELECT … FOR UPDATE`. This happens in the same transaction as the register rows and the PDF render.
- If the render fails (for example a 503), the transaction is rolled back, so no number is consumed. Concurrency is covered by a test that uses two real connections.
- The prefix is unique and frozen once issued, so a serial always points to exactly one template.

**Verification**
- Staff look a serial up with `student_certificate:view` or `generate_certificate:view`.
- The public endpoint needs the serial **and** the 8-character verification code printed on the certificate. Serials are sequential and could otherwise be enumerated.
- It is rate-limited to 30 requests per 15 minutes per IP, and answers 404 when the certificate module is disabled.
- It returns only the serial, status, certificate name, student name, issue date, revocation date and school name.
- An unknown serial and a wrong code give the same 404.

**Re-print, revoke and delete**
- Re-prints use the HTML snapshot taken at issue time, so later template edits do not change old certificates.
- Revocation is permanent and audited, and the certificate stays in the register.

**ID cards**
- Fields are whitelists per kind. Cards are CR80 size: 10 horizontal cards (2 × 5) or 9 vertical cards (3 × 3) fit on an A4 page.
- The optional barcode is Code 128 of the admission number or employee ID. Code set C is used for even-length digit strings and B otherwise; characters it cannot encode print no barcode. The SVG contains only `<rect>` elements, so it is safe to inline.
- Generation is audited (template, count and ids). No other record is stored.

**Alumni**
- An alumnus is a non-deleted student whose **latest** enrollment (by academic-year start date) has the status `alumni` or `left`. The pass-out year and class come from that enrollment.
- Nothing is copied, so a promotion "leave" shows up at once, and a student enrolled again later drops out of the list.
- Profiles are extras that staff maintain.
- The notification contact is the profile's email or phone, falling back to the student's own. Legacy used only the manually entered alumni contact.

**Alumni events**
- Notifications go through `notify_safely(…, "alumni_event", …)` with raw-address recipients (`RecipientType.ADDRESS`, `ref_id` = student id).
- The channels are those the admin ticks, intersected with the Notification Settings channel toggles. Legacy bypassed the settings; fixes quirk #7.
- The template text can be edited under Notification settings.
- The dedupe key is `alumni_event:{id}:{round}`, so re-sending skips alumni already notified, and `resend=true` starts a new round.
- Recipients without an address are logged as `skipped`.

**Student CV**
- The CV is plain text in bounded fields, and the PDF template autoescapes it.
- The settings choose the printed sections (in order) and whether to show the photo, contact details and guardian.
- In the portal, students may edit (with `portal_edit`), and students and parents may download (with `portal_download`).

## Ported vs deliberately changed

| Legacy (docs/23, fixes) | Rewrite |
|---|---|
| `[column]` placeholders that could print any selected column, including `user_tbl_password`. Unescaped output, and blanks printed as literal `[tag]`. | A whitelisted `{{ ns.field }}` registry, validation on save, a sandbox with autoescape, re-sanitising, and blanks as "". |
| Certificates printed from the browser, with no number or register. | One combined PDF with a page per student, a register with gap-free serials, verification codes, revoke and re-print. |
| Header, body and footer offset/width pixel settings. | Page size and orientation, rich-text header/body/footer, background, signature, photo and logo toggles. The pixel offsets were not ported. |
| ID cards with a barcode or QR code image regenerated on every edit (`scan_code_type`). | Code 128 SVG generated at print time. **QR codes are not implemented.** |
| The single-student generate routes called a missing model method. | Removed. Generation takes any list of students or staff. |
| ID-card delete, previews and generation had no RBAC; Resume had no `hasPrivilege` at all; alumni add/delete and events had none. | Every endpoint declares its catalog key (the portal endpoints check ownership instead). |
| Alumni were only `student_session.is_alumni`, with contacts typed in by hand. | Alumni are derived from enrollments with status `alumni` or `left`, with profile extras and a fallback to the student's own contact. |
| Alumni mail bypassed the notification settings, and the SMS template id was typed on the form. | `notify_safely` with an editable `alumni_event` template, the channel toggles respected, logs and dedupe. |
| The `alumni_events.show_onwebsite` flag had no reader. | Not ported (see the gaps). |
| The CV used four tables with `student_id` stored as varchar and fields printed unescaped. | One `student_cvs` row with validated JSONB lists, and an escaped PDF. |
| `student_resume_download` let students download from the portal. | `portal_download`, plus a new `portal_edit` (students only). |

## Edits outside my packages

- `app/modules/communications/events.py`: appended one `EventDef` for `alumni_event`. Its variables are `event_title`, `event_date` and `venue`; its default channels are email and SMS; `audiences=()`, since the recipients are raw addresses. The change is additive and the communications tests still pass.
- `src/config/navigation.ts`: flipped these items to `ready`: `student_cv_build`, `student_cv_download`, `student_certificates`, `generate_certificate`, `student_id_cards`, `generate_student_id_card`, `staff_id_cards`, `generate_staff_id_card`, `manage_alumni`, `alumni_events` and `report_alumni`.
- `src/config/portal-navigation.ts`: added the item `cv` (`/portal/cv`, module `student_cv`, `feature: null`, icon `FileText`).
- `src/messages/en.json`: added the namespaces `certificates`, `alumni` and `studentCv`, and the shared key `portal.nav.cv` ("My CV").
- `src/mocks/handlers.ts`: one import and one spread for `certificatesHandlers`.

I made no other changes to shared code. Shared models (students, enrollments, guardians, staff, classes, files, school settings) are read directly, as the other modules do. The portal flags use `portal.service.ensure_feature`, HTML is cleaned with `communications.sanitizer.sanitize_html`, uploads go through `files.service.save_upload`, and "today" comes from `dashboard.service.school_today`.

## Frontend

| Route | Component |
|---|---|
| `/admin/certificates` | Two tabs. **Templates:** a DataTable plus a sheet with placeholder chips that insert at the cursor, a live server preview in a sandboxed iframe, images and a PDF preview. **Issued certificates:** a status filter, re-print, revoke (with a reason) and a serial lookup. |
| `/admin/certificates/generate` | Pick a template and an issue date, then select students by class-section or search (up to 200). Downloads the PDF. |
| `/admin/id-cards/students` and `/admin/id-cards/staff` | A template DataTable plus a sheet with a to-scale client preview (`IdCardPreview`), the field checklist, colour pickers and images. |
| `/admin/id-cards/students/generate` and `/admin/id-cards/staff/generate` | Pick a template and select people. Downloads the PDF. |
| `/admin/alumni` | Filters (year, class, status), the profile dialog with a photo, and removing the profile. |
| `/admin/alumni/events` | A DataTable with upcoming/past, an event sheet (audience), a photos dialog and a notify dialog that shows the result counts. |
| `/admin/reports/alumni` | Filters, a DataTable and a server CSV export of every row. |
| `/admin/students/cv` and `/admin/students/cv/[studentId]` | A student list with CV status, the CV settings dialog, and the CV editor (repeatable sections; sections that are not printed are flagged). |
| `/admin/students/cv/download` | Per-row PDF and a bulk PDF of the current page. |
| `/portal/cv` | The CV editor for students, or read-only for parents, plus the download. Shows the "not enabled" page when the module or the settings are off. |

There are 13 Vitest tests:
- `id-card-preview.test.tsx`;
- `certificate-templates-page.test.tsx`: list, validation, create, permission;
- `cv-editor.test.tsx`;
- `portal-cv-page.test.tsx`: student edit, parent read-only, module off;
- `alumni/schemas.test.ts`.

## Checks (at handover)

| Check | Result |
|---|---|
| Backend `uv run ruff check` | Passes for the whole repo. |
| Backend `uv run ruff format --check` | Passes for the whole repo. |
| Backend `uv run pytest tests/modules/{certificates,alumni,student_cv}` | **51 passed.** Real Jinja templates render; only `pdf._html_to_pdf` is stubbed. The 503 path is tested too. |
| Frontend `npm run typecheck` | Clean. |
| Frontend `npm run test` | 154 passed. |
| Frontend `npm run lint` | My files are clean. The remaining errors are in other agents' in-progress files (`features/homework`, `features/transport`). |

`mypy` on these packages still reports `Select[Any]` variance issues, the same pre-existing pattern as the other modules. It is not a required check.

**Manual run:**
- The API ran on port 8116 against a throwaway `test_p4_certs_manual` database (create_all plus seeds).
- Templates, preview, the student pickers, alumni, events, CSV, CV save, list and settings, the public verify 404 and the CORS preflight from `localhost:3116` all behaved as expected.
- Generating PDFs answered 503 `pdf_unavailable`, because Pango is not installed, and the register stayed empty afterwards (gap-free).
- The frontend dev server on port 3116 compiled and served all 13 routes (HTTP 200).
- Both servers were stopped.

## Remaining gaps

- **QR codes** on ID cards are not implemented, because they would need a dependency. Only Code 128 barcodes are available.
- **A public verification page** is not built. Only the public API exists (`POST /public/certificates/verify`). The public website owner can add a page for it.
- **Staff certificates** (legacy `created_for`) are not implemented: certificates are for students only, and there is no `staff_certificate` key.
- **Custom fields and category/house placeholders** are not in the registry. Custom-field definitions are not built, and categories and houses belong to the students module. They can be added to `PLACEHOLDERS` later; the registry is the single place to change.
- **Alumni events on the website** (`show_onwebsite`) are not exposed to the CMS.
- **The portal CV nav item** has no portal feature flag, because `PORTAL_FEATURES` has no `student_cv` key. It is gated by the module toggle, and the page explains when the CV settings disable it.
- **ID-card generation is not recorded per person** (only audited), and cards carry no serial numbers.
- **PDF output was only checked with WeasyPrint stubbed.** The CSS sizes (CR80 cards, page boxes) should be checked visually once Pango is available.

## Requests

- **Coordinator: an Alembic revision** for `certificate_templates`, `certificate_serial_counters`, `certificate_issues`, `id_card_templates`, `alumni_profiles`, `alumni_events`, `alumni_event_photos` and `student_cvs`. It also needs the partial and functional unique indexes: `uq_certificate_templates_name_lower`, `uq_certificate_templates_serial_prefix_lower` and `uq_id_card_templates_kind_name_lower`.
- **Platform owner:** please review the added `alumni_event` notification event (`communications/events.py`).
- **Optional, foundation:** a `student_cv` portal feature key in `PORTAL_FEATURES`, so the CV page can be toggled per panel like the other portal sections. I need no new permission keys and no dependencies.
