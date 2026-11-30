# Module report: System Settings (part 2) and the User Log

Phase 4. Covers the nav items `sms_settings`, `email_settings`, `print_header_footer`, `languages`, `currencies`, `file_types`, `backup_restore` and `report_user_log`. Legacy reference: docs/62 (§3.11–3.13), docs/61, docs/02 §7, docs/51 §3/§5, docs/64, and the fixes P22, P24, P28 and P29 in docs/fixes/01-platform.md.

## Package layout

| Package | What |
|---|---|
| `app/modules/system_config/` | Email and SMS delivery accounts (`messaging.py`), secrets at rest (`secret_box.py`), print header/footer (`print_templates.py`, plus the PDF partials in `templates/pdf/system_config/`), currencies (`currencies.py`), file types (`upload_rules.py`), and the hook registration (`hooks.py`, run from `__init__.py`). |
| `app/modules/languages/` | Offered languages, the school default, translation overrides and each user's language. |
| `app/modules/backups/` | `pg_dump` backups into the app storage (`service.py`, `dump.py`), the ARQ jobs (`jobs.py`) and the restore CLI (`restore.py`). |
| `app/modules/user_logs/` | Login history (written by `auth`), the report, CSV export, retention (`jobs.py`) and purge. |
| `apps/frontend/src/features/system-config/` | Every page above, the language switcher, the currency helpers (`currency.ts`) and the translation-editor helpers (`messages.ts`). |

## Tables (new; no Alembic revision, see "Requests")

| Table | Notes |
|---|---|
| `system_config_email` | Singleton (`singleton` + CHECK). `enabled`, `host`, `port`, `security` (`none` / `ssl` / `starttls`), `username`, `password_encrypted`, `from_name`, `from_address`, `reply_to`, `timeout_seconds`, `updated_by_id → users`. |
| `system_config_sms` | Singleton. `enabled`, `provider` (a key of `app.integrations.sms`), `options` JSONB `{provider: {field: value}}` (non-secret), `secrets_encrypted` JSONB with the same shape (Fernet tokens), `updated_by_id`. |
| `system_config_print_templates` | One row per `kind` (unique): `fee_receipt`, `payslip`, `marksheet`, `admit_card`, `certificate`, `general`. `header_image_file_id → files` (RESTRICT), sanitised `header_html` and `footer_html`, `updated_by_id`. |
| `system_config_currencies` | `code` (unique), `name`, `symbol`, `decimal_places` (0–4, CHECK), `symbol_position` (`before` / `after`), `exchange_rate` `Numeric(18,6)` (> 0, CHECK), `is_active`. |
| `system_config_upload_rules` | One row per `category` (unique): `images`, `documents`, `attachments`. `extensions` JSONB list, `max_bytes` (≥ 1024), `updated_by_id`. No row means the built-in defaults. |
| `language_locales` | `code` (unique), `name`, `native_name`, `is_rtl`, `is_enabled` (offered in the switchers), `is_builtin` (bundled with the frontend). |
| `language_overrides` | `language_id → language_locales` (RESTRICT), `namespace`, `key` (dotted for nested messages), `value`, `updated_by_id`. Unique on (`language_id`, `namespace`, `key`). |
| `language_user_preferences` | `user_id` (unique) `→ users`, `locale` (a code; ignored when that language is no longer enabled). |
| `backup_archives` | `filename`, `storage_key` (unique), `status` (`pending` / `running` / `completed` / `failed`), `trigger` (`manual` / `scheduled`), `size_bytes`, `sha256`, `error`, `started_at`, `finished_at`, `created_by_id`. |
| `backup_settings` | Singleton. `retention_count` (1–100, default 7), `schedule_enabled`, `schedule_hour` (0–23, school timezone). |
| `user_log_entries` | `user_id → users` (**SET NULL**, like `audit_logs`), `username` (what was typed), `user_type`, `role_name` (snapshot), `result` (`success` / `invalid_credentials` / `locked` / `disabled`), `ip_address`, `user_agent`, `created_at`. Indexed on `created_at` and (`user_id`, `created_at`). |
| `user_log_settings` | Singleton. `retention_days` (30–3650, default 365). |

## Endpoints (`/api/v1`)

### Email and SMS

| Method and path | Permission | Notes |
|---|---|---|
| `GET /email-settings` | `email_setting:view` | Saved SMTP account, or the env values when nothing is saved. The password is never returned: `password_set`, `password_source` (`database` / `environment`), `secret_storage`, `effective_source` (`database` / `environment` / `console`), plus a non-secret `env` summary. |
| `PUT /email-settings` | `email_setting:edit` | Full replace. `password` is write-only: omitted or null keeps it, `""` removes it. Without secret storage, sending a password gives 422 `secret_storage_unavailable`. Audited, with the password recorded only as "changed" or "removed". |
| `POST /email-settings/test` `{to}` | `email_setting:edit` | Sends through the account real mail uses right now (see "Precedence"). A provider error gives 400 `email_test_failed` with the SMTP error. Audited (`test` / `test_failed`). |
| `GET /sms-settings` | `sms_setting:view` | `providers` (each one's fields, with the secret flag and `env_var`), `options` (non-secret values per provider), and `secrets` (`{provider: {field: {is_set, source}}}`). |
| `PUT /sms-settings` `{enabled, provider, values}` | `sms_setting:edit` | Values for the selected provider. Unknown fields give 422. Secret fields: omitted keeps them, `""` removes them. When enabled, missing required fields give 422 `sms_settings_incomplete` (`details.missing`). The values of other providers are kept. |
| `POST /sms-settings/test` `{to, message?}` | `sms_setting:edit` | 400 `sms_test_failed` on provider error. The phone number is normalised to `+digits`. |

### Print header and footer

| Method and path | Permission | Notes |
|---|---|---|
| `GET /print-templates` | `print_header_footer:view` | All six kinds, in a fixed order (a plain list; there are always six). |
| `GET /print-templates/{kind}` | `print_header_footer:view` | 404 for an unknown kind. |
| `PUT /print-templates/{kind}` `{header_html, footer_html, header_image_file_id}` | `print_header_footer:edit` | HTML is sanitised (allowlist), and every `<img>` is removed. The image must be an uploaded image the actor can access. Audited. |
| `POST /print-templates/{kind}/header-image` (multipart `file`) | `print_header_footer:edit` | Through `files.save_upload` with `kind=image`. Returns the template with a short-lived signed `header_image_url`. |

### Currencies

| Method and path | Permission | Notes |
|---|---|---|
| `GET /currencies` | `currency:view` | `Page`. Takes `?q=` (code or name), `?is_active=`, and `sort` (code, name, is_active, exchange_rate). The list is seeded on first use (44 ISO currencies plus the school's base). `is_base` marks `school_settings.currency_code`. |
| `GET /currencies/active` | portal users, or `currency_switcher:view` or `currency:view` | `{base, items}` for a display-currency switcher. |
| `GET /currencies/{id}` | `currency:view` | |
| `PATCH /currencies/{id}` | `currency:edit` | name, symbol, decimal_places, symbol_position, exchange_rate, is_active. For the base currency, a rate other than 1 gives 422 `base_currency_rate` and deactivating it gives 422 `base_currency_inactive`. |

### File types

| Method and path | Permission | Notes |
|---|---|---|
| `GET /upload-rules` | `file:view` | Three categories. Each has its effective extensions and max size, the safe built-in types with their canonical MIME type, the env ceiling (`ceiling_bytes`), the always-forbidden list, and `is_default`. |
| `GET /upload-rules/effective` | any signed-in user | `{images, documents, attachments}: {extensions, max_bytes}`, as hints for upload fields. |
| `PUT /upload-rules/{category}` `{extensions, max_bytes}` | `file:add` | 422 for `forbidden_extension`, `unsupported_extension` (not a safe built-in for that category) and `max_size_too_large` (above the env ceiling). Audited. |
| `DELETE /upload-rules/{category}` | `file:delete` | Resets the category to the defaults. Audited. |

The catalog gives `file` only VAD, so "save the rules" uses `add` (legacy `addfiletype`) and "reset" uses `delete`.

### Languages

| Method and path | Permission | Notes |
|---|---|---|
| `GET /languages/enabled` | **public** | `{default, items:[{code, name, native_name, is_rtl, is_default}]}`. Sent with `Cache-Control: public, max-age=60, stale-while-revalidate=300`. |
| `GET /languages/{code}/messages` | **public** | The overrides of an enabled language as a nested next-intl object, with `version`. Uses an `ETag`, so `If-None-Match` gets a 304. 404 when the language is unknown or disabled. |
| `GET /languages/me` / `PUT /languages/me` `{locale}` | signed-in user | The user's own language. `can_change`: portal users always; staff need `language_switcher:view` to save (otherwise 403). A language that isn't enabled gives 422 `language_not_enabled`. |
| `PUT /languages/default` `{code}` | `language:edit` | Writes `school_settings.locale` and `is_rtl` through `settings.service.update_settings`, so it is audited there. |
| `GET /languages` | `language:view` | `Page`, with `?q=` and `?is_enabled=`. Each item has `is_default` and `override_count`. |
| `POST /languages` | `language:add` | Adds a custom language (it starts as English). The code must match the shape of `school_settings.locale`. 409 if the code already exists. |
| `GET /languages/{id}` / `PATCH /languages/{id}` | `language:view` / `language:edit` | Changes name, native name, RTL, and whether it is enabled. The default language cannot be disabled (422 `default_language`). Changing the RTL flag of the default language also updates `school_settings.is_rtl`. |
| `DELETE /languages/{id}` | `language:delete` | 409 for a bundled language, the default language, or a language that still has translations. |
| `GET /languages/{id}/overrides` | `language:view` | `Page`, with `?namespace=` and `?q=` (key or value). |
| `PUT /languages/{id}/overrides` `{namespace, key, value}` | `language:edit` | Upserts one override. The namespace and key shapes are validated. Unbalanced ICU braces give 422. A parent or child key clash (`items` vs `items.users`) gives 409. Audited. |
| `DELETE /languages/{id}/overrides/{override_id}` | `language:edit` | Reverts one text to the bundled version. |
| `DELETE /languages/{id}/overrides` | `language:delete` | Clears every override of a language. |

### Backups (super admin only)

Every endpoint needs the catalog permission **and** a super-admin account (fix P28).

| Method and path | Permission | Notes |
|---|---|---|
| `GET /backups` | `backup:view` | `Page`, newest first, with `?status=`. |
| `POST /backups` | `backup:add` | Returns 202 with the row. With ARQ it enqueues `run_backup`; with the inline queue (tests, tiny setups) it runs in the request. A backup still in progress gives 409. |
| `GET /backups/{id}/download` | `backup:view` | `application/octet-stream`, `Content-Disposition: attachment`, `no-store`. Only completed backups (otherwise 409). Audited. |
| `GET /backups/{id}/restore-command` | `restore:view` | The CLI command and the steps to follow. There is **no restore endpoint**. |
| `DELETE /backups/{id}` | `backup:delete` | Deletes the storage object and the row. 409 while the backup is in progress. Audited. |
| `GET /backups/settings` / `PUT /backups/settings` | `backup:view` / `backup:add` | Retention count, schedule on/off and hour. `pg_dump_available` reports whether the server has the tool. |

### User log

| Method and path | Permission | Notes |
|---|---|---|
| `GET /user-logs` | `user_log:view` | `Page`. Filters: `q` (username, IP or role), `result`, `user_type`, `user_id`, `date_from` and `date_to` (school-timezone days). Sort keys: created_at, username, result, ip_address. |
| `GET /user-logs/export` | `user_log:view` | CSV with the same filters, newest first, capped at 50 000 rows. Formula injection is neutralised (usernames and user agents are attacker-typed). The export is audited. |
| `GET /user-logs/settings` | `user_log:view` | |
| `PUT /user-logs/settings` `{retention_days}` | super admin (+ `user_log:view`) | 30–3650 days. |
| `POST /user-logs/purge` `{older_than_days}` | super admin (+ `user_log:view`) | Deletes entries older than N days. Audited. There is no per-entry delete. |

## Business rules

### Delivery precedence (email and SMS)

- **Email** (`get_email_sender()`):
  1. `EMAIL_BACKEND=console` (dev and tests) always uses the console sender.
  2. Otherwise the saved SMTP account, when it is enabled.
  3. Otherwise the `SMTP_*` and `EMAIL_FROM_*` env settings.
- **SMS** (`get_sms_sender()`):
  1. `APP_ENV=test` always uses the env sender (the console outbox).
  2. Otherwise the saved provider, when it is enabled.
  3. Otherwise `SMS_PROVIDER` from the env.

  SMS differs from email because `SMS_PROVIDER=console` is the *default*, meaning "not configured", so it must not block the saved gateway.
- **Loaders.** The saved configuration is read by loaders that `system_config` registers with the integrations. Each loader opens its own short session, the result is cached for 30 s per process, and saving invalidates the cache in that process. Workers pick up a change within 30 s. If a loader fails (for example, a database without the tables), sending falls back to the env and a warning is logged.
- **"Send test"** uses exactly the route real messages take. In tests that means the console. The DB-account paths are tested by calling the service with explicit settings.
- **Secrets** are never returned or logged, and the audit trail records only "changed" or "removed".
  - With the optional `cryptography` package, secrets are stored with Fernet, using a key derived from `SECRET_KEY` with HMAC-SHA256 and a context label.
  - `cryptography` is **not installed** (checked with `uv run python -c "import cryptography"`), so this deployment is **env-only**: the UI disables the secret inputs and names the env variable (`SMTP_PASSWORD`, `TWILIO_AUTH_TOKEN`), and the API refuses stored secrets with `secret_storage_unavailable`.
  - Installing the package turns on DB storage with no code change. The tests exercise that path with a fake Fernet.
  - Rotating `SECRET_KEY` makes stored secrets unreadable; they are then treated as "not set".
- **Adding an SMS provider:** register an `SmsProvider` (its fields, which ones are secret, and the `env_var` fallback) and a factory in `app/integrations/sms/base.py`; see the docstring there. The settings page renders fields from that metadata. Twilio and console are registered today.

### Print header and footer

- **Sanitising.** HTML is cleaned with `communications.sanitizer` on save and again on read. Every `<img>` is also stripped, because WeasyPrint fetches remote URLs (SSRF). The header image is a separate validated upload, inlined as a `data:` URI.
- **Fallback.** `get_print_template(db, kind, storage=None)` returns a `PrintTemplateContext` (`header_html`, `footer_html`, `header_image`, `has_header`, `has_footer`). A kind with nothing configured falls back to `general`. It never raises for missing configuration. When `storage` is not given, it uses `create_storage(settings)`, which is the same backend the app uses.
- **Using it in another module's PDF:**
  ```python
  from app.modules.system_config.print_templates import get_print_template
  context["print_template"] = await get_print_template(db, "certificate", storage)
  ```
  ```jinja
  {% include "system_config/print_header.html" %}   {# renders nothing when unset #}
  {% if not (print_template is defined and print_template and print_template.has_header) %}
    ...the template's own name/address block...
  {% endif %}
  ...
  {% include "system_config/print_footer.html" %}
  ```
- **Wired:** the fee receipt (`fees/collection.py` and `fees/receipt.html`) and the payslip (`hr/payroll_service.py` and `hr/payslip.html`). When a header is configured it replaces the default school-name block; when nothing is configured the output is unchanged. **Not wired:** the exam marksheet and admit card, which already have their own designable templates (`exam_print_templates`); a follow-up for the exams owner. Certificates and ID cards belong to the certificates module.

### Currencies

- The base currency is always `school_settings.currency_code`; it is changed in General Settings. Amounts are stored only in the base currency. Its rate is fixed at 1 and it is always active.
- `exchange_rate` is the number of units of the currency per 1 unit of the base currency, stored as `Numeric(18,6)`.
- `convert_from_base(amount, rate, places)` and `convert_amount(db, amount, code)` are public helpers that round half-up and are unit-tested. The frontend mirror is `features/system-config/currency.ts` (`convertFromBase`, BigInt decimal maths, no floats).
- After the base currency changes in General Settings, the other rates must be reviewed. They are not reset.
- **Display-currency switcher: not wired into `<Money>`.** Wiring it would silently change every displayed amount while every input (MoneyField) and CSV stays in the base currency, which is a product decision. `GET /currencies/active` and the helpers are ready for it.

### File types

- **The hook.** `app.core.storage` has a provider hook: `register_upload_rule_provider`, `resolve_upload_limits`, `clamp_upload_rule` and `UploadRule`/`UploadLimits`. `files.service.save_upload`, which every upload in the app goes through, now asks it for the limits.
- **Rules can only tighten the defaults:**
  - extensions are intersected with the safe built-in list for that kind;
  - `FORBIDDEN_EXTENSIONS` (svg, html, js, php, exe, …) never pass;
  - the size is capped at the env ceiling (`UPLOAD_IMAGE_MAX_BYTES` / `UPLOAD_MAX_BYTES`), which remains the operator's hard limit.
- **Categories:** `images` → `FileKind.IMAGE`, `documents` → `DOCUMENT`, `attachments` → `ANY`.
- **MIME types are not configurable.** Each extension has one canonical type and the content is sniffed against it.
- **Robustness.** The provider uses `no_autoflush` and probes the table with `to_regclass` first, so a database without the migration behaves like "defaults". A provider error also falls back to the defaults.

### Languages

- **Built-in languages.** The bundled locales (`en`, `ar`) are seeded idempotently (`INSERT … ON CONFLICT DO NOTHING`) and can't be deleted. Custom languages start as English plus their overrides.
- **Default language.** The default is `school_settings.locale`. It can't be disabled or deleted.
- **Frontend loader** (`src/i18n/request.ts` + `overrides.ts`):
  - **Locale:** the cookie locale, if that language is enabled; otherwise the school default; otherwise `en`.
  - **Messages:** `en.json`, then the bundled locale file, then the DB overrides, so missing keys still fall back to English.
  - **Caching:** both API reads use Next's data cache (`revalidate: 60`), a 1.5 s timeout and a 30 s back-off after a failure. They are skipped in mock mode and under test.
  - **RTL:** `directionFor()` takes the RTL flags from the API, falling back to a built-in list of RTL languages.
  - **API URL:** the server side reads `API_INTERNAL_URL` when set (needed in Docker), otherwise `NEXT_PUBLIC_API_URL`.
- **Overrides** are validated on both sides: balanced braces, and (in the editor) no ICU arguments the English source does not have. A broken message would otherwise render as its key.
- **Switcher.**
  - It lists the enabled languages, or the bundled ones if the API is unavailable.
  - A signed-in user's choice is saved with `PUT /languages/me`, and the stored preference is re-applied once per browser session, for example right after sign-in.
  - Staff without `language_switcher:view` don't get the switcher (legacy parity). Portal users and signed-out visitors always get it.

### Backups

- **The dump.**
  - `pg_dump --format=custom --no-owner --no-privileges --compress=6` runs into a temporary file, then into the storage under `backups/YYYY/MM/<timestamp>-<random>.dump`.
  - The password goes through `PGPASSWORD`, never argv, and is masked in error text.
  - The SHA-256 and size are recorded.
- **One at a time.** Only one backup can run at once. A pending or running backup older than 2 hours is marked failed ("Interrupted"), so a crashed worker can't block backups forever.
- **Retention.** After each success, only the newest `retention_count` completed backups are kept (their storage objects are deleted too). Failed rows are pruned after 30 days.
- **Schedule.** `scheduled_backup` is a cron at :05 every hour. It acts when the schedule is enabled and the school-timezone hour matches, at most once per 20 h, so it is idempotent.
- **Restore** is CLI-only. `python -m app.modules.backups.restore (FILE | --backup-id N) [--database-url URL] [--confirm DBNAME]`:
  - it asks you to type the database name; without a TTY, `--confirm` must match exactly;
  - it then runs `pg_restore --clean --if-exists --single-transaction --exit-on-error`, so a failure changes nothing;
  - tests mock the subprocess runner.
- **Tooling.** The Dockerfile runtime stage installs `postgresql-client-17` from the PGDG apt repository; Debian's v15 refuses a v17 server. This was verified in a throwaway `python:3.12-slim-bookworm` container (pg_dump 17.11).

### User log

- **Recording.** `auth.service.login` records every attempt through `user_logs.service.record_login`:
  - a correct password → `success`;
  - a wrong password or unknown user → `invalid_credentials`, with `user_id` when the account exists;
  - a lockout (5 failures per username and IP) → `locked`;
  - a correct password on a disabled account or a closed portal → `disabled`.

  An IP flood (the per-IP limiter) is not recorded, to avoid write amplification.
- **It never blocks a login.** The insert is skipped when the table does not exist yet (`to_regclass` probe), and any error is logged and swallowed.
- **Retention.** `purge_expired_user_logs` is a daily cron at 02:30 UTC.

## Ported vs deliberately changed

- **Ported:**
  - SMTP settings and the test email;
  - SMS gateway settings, with Twilio as the provider;
  - print header image plus HTML per document type;
  - languages with enable/default/RTL, and a per-user language;
  - currencies with symbol, rate and active flag, and the base currency;
  - file-type whitelist and sizes;
  - backup create/list/download/delete;
  - User Log report with role tabs, now filters.
- **Changed:**
  - **Secrets.** Legacy kept them in plain text in the DB. Now they are encrypted or env-only, and write-only in the API.
  - **Permissions.** Every endpoint checks its permission; legacy left default language, RTL, delete, currency and file-type saves open (P24, P29, and docs/61 §8).
  - **Backups** are super admin only (P28). They are no longer web-reachable files, they are stored with random keys, and they use custom-format `pg_dump` instead of DROP/INSERT text dumps. They have retention (legacy kept them forever) and a schedule instead of the cron key.
  - **Restore** is removed from HTTP. Legacy executed `.sql` line by line over a hard-coded `localhost` connection, without a transaction.
  - **User log.**
    - Failures are logged too; legacy logged successes only.
    - It is read-only. A super-admin purge, by age only, replaces the legacy bulk wipe over GET (P22).
    - It has retention.
  - **File types** can only narrow the safe defaults. SVG, HTML, APK and similar types are never allowed (legacy seeded svg/apk/rar). MIME types come from content sniffing rather than a client-supplied list.
  - **Print** HTML is sanitised and images in the HTML are removed (SSRF). The six kinds map to the documents the rewrite prints; legacy had `online_admission_receipt` and `online_exam`, now covered by `general`.
  - **Languages.**
    - The legacy 77 language folders and the dead `lang_keys` phrase editor are replaced by bundled locales plus a real per-key override editor.
    - Deleting a custom language never deletes files.
    - The Yandex auto-translate (hard-coded key) is not ported.
  - **Currency.** The legacy session-level display conversion is not wired into every amount (see above).
- **Legacy only (not ported):** AWS SES and PHP `mail()`; the other ten SMS gateways (each one is a small adapter now); the cron secret key.

## Edits outside my packages

| File | Change |
|---|---|
| `apps/backend/app/core/storage.py` | Additive hook: `UploadRule`, `UploadLimits`, `register_upload_rule_provider`, `default_max_bytes`, `safe_extensions`, `clamp_upload_rule`, `resolve_upload_limits`. |
| `apps/backend/app/modules/files/service.py` | `save_upload` gets its size and extension limits from `resolve_upload_limits` (intersected with the caller's `allowed_extensions`). The signature is unchanged; `max_bytes_for` is kept. |
| `apps/backend/app/integrations/email/*` | `SmtpConfig`; `SmtpEmailSender` and `build_mime` accept `Settings` or `SmtpConfig`. New: the config-loader hook with a 30 s cache, `ConfiguredEmailSender`, `get_email_sender()` returning it unless `EMAIL_BACKEND=console`, and Reply-To from the config. |
| `apps/backend/app/integrations/sms/*` | `TwilioCredentials`; `TwilioSmsSender` accepts `Settings` or credentials. New: the provider registry (`SmsProvider`, `SmsProviderField`, `register_sms_provider`, `build_sms_sender`), the config-loader hook, `ConfiguredSmsSender`, and `env_sms_sender`. `get_sms_sender()` returns the env sender under `APP_ENV=test`. |
| `apps/backend/app/modules/auth/service.py` | Additive: `_log_attempt` calls `user_logs.service.record_login` on success, invalid credentials, lockout and disabled account. Existing behaviour is unchanged. |
| `apps/backend/app/modules/fees/collection.py` and `fees/templates/pdf/fees/receipt.html` | `receipt_context` adds `print_template`; the template includes the header and footer partials. |
| `apps/backend/app/modules/hr/payroll_service.py` and `hr/templates/pdf/hr/payslip.html` | Same as the receipt, for the payslip. |
| `apps/backend/Dockerfile` | Runtime stage: `postgresql-client-17` from PGDG. |
| `apps/frontend/src/i18n/{config,request,actions}.ts` and the new `overrides.ts` | The DB overrides merge, enabled and custom locales, the RTL registry, and `setLocaleAction` accepting any well-formed code. |
| `apps/frontend/src/components/layout/locale-switcher.tsx` | Now re-exports `features/system-config/components/language-switcher`. |
| `apps/frontend/src/config/navigation.ts` | My 8 items set to `ready`. |
| `apps/frontend/src/messages/en.json` | New `systemConfig` namespace. |
| `apps/frontend/src/mocks/handlers.ts` | One import and one spread for `system-config-handlers.ts`. |

The other modules' public functions I used, unchanged: `settings.service.update_settings`, `files.service.save_upload` / `get_accessible` / `signed_url`, `files.repository.get`, `communications.sanitizer.sanitize_html`, `dashboard.helpers.school_zone` / `utc_bounds`.

## Frontend

- **Routes:** `/admin/settings/{email,sms,print-templates,languages,currencies,files,backups}` and `/admin/reports/user-log`. Each page is thin and renders one component from `features/system-config`.
- **Pages:**
  - email settings (secret badge, remove-password option, test email);
  - SMS settings (fields rendered from provider metadata, test SMS);
  - print templates (one tab per document kind, image upload, sandboxed `<iframe srcDoc>` preview);
  - currencies (DataTable, edit dialog with a conversion preview, base rules);
  - file types (one card per category, extension checkboxes with MIME types, KB size checked against the ceiling, reset);
  - languages (DataTable and dialog, make default, delete; a Translations tab with language/namespace/search and per-key edit/revert checked against the English source's placeholders);
  - backups (super admin: create, live refresh while running, download, restore instructions, delete, retention and schedule);
  - user log (filters, server-side CSV export; retention and purge cards for super admins).
- **Shared changes:** the header language switcher.
- **Tests (Vitest, 24):**
  - `currency.test.ts`, `messages.test.ts`, `i18n/overrides.test.ts`;
  - `components/settings-helpers.test.ts` (SMS draft logic, size parsing, formatters);
  - `components/email-settings-page.test.tsx` (write-only password, removal, validation, env-only mode).
- **Mocks:** `src/mocks/system-config-handlers.ts` covers every endpoint above.

## Checks

- **Backend:**
  - `uv run ruff check` and `ruff format --check` pass on the whole tree;
  - `uv run mypy app/core` (strict) and mypy on my packages are clean;
  - `pytest tests/modules/{system_config,languages,backups,user_logs}` passes: 89 tests;
  - fees and HR (105), auth/core/integrations/settings (77) still pass.
- **Frontend:**
  - `npm run lint` and `npm run typecheck` show errors only in other agents' in-progress files (homework, hostel, chat); mine are clean;
  - my 24 Vitest tests pass;
  - full `npm run test` failures were timeouts in other modules' tests under parallel load.

## Remaining gaps

- **Display currency:** a currency switcher in the header and conversion in `<Money>` need a product decision (see Currencies).
- **Upload fields:** the frontend `FileUploadField` still uses its own fixed `MAX_UPLOAD_BYTES` hint; the server enforces the rules either way. It could read `GET /upload-rules/effective`.
- **Exam PDFs:** the marksheet and admit card do not use the print header/footer (exams has its own templates); left to the exams owner.
- **Large databases:**
  - backups are read into memory before `storage.save`, because the `Storage` protocol has no streaming `save`;
  - ARQ's `job_timeout=300` bounds a backup.
- **SMS gateways:** only Twilio and console exist. MSG91, Clickatell and others are new adapters.
- **Replaced header images** stay as orphan rows in `files`.

## Requests

1. **Alembic revision** (coordinator) for: `system_config_email`, `system_config_sms`, `system_config_print_templates`, `system_config_currencies`, `system_config_upload_rules`, `language_locales`, `language_overrides`, `language_user_preferences`, `backup_archives`, `backup_settings`, `user_log_entries`, `user_log_settings`.
2. **Optional dependency** `cryptography` (backend): it enables encrypted storage of SMTP and SMS secrets with no code change. Without it, secrets stay env-only.
3. **docker-compose:** set `API_INTERNAL_URL=http://backend:8000/api/v1` on the frontend service, so the server-side message loader can reach the API inside the network. Without it, the loader quietly uses only the bundled messages.
4. **Worker:** raise `job_timeout` in `app/workers/worker.py`, or allow a per-job timeout for `run_backup`, for databases that take more than 5 minutes to dump.
5. **Optional, shared `validation` namespace:** `invalid_host` and `invalid_rate`. They currently come from `systemConfig` through translated zod messages.
