# Fees, payments and finance (module report)

Backend packages: `apps/backend/app/modules/fees`, `payments`, `finance`.
Frontend: `apps/frontend/src/features/{fees,payments,finance}` and the admin routes listed below.
Tests: `apps/backend/tests/modules/{fees,payments,finance}` (68 tests) and
`src/features/fees/components/allocation-form.test.tsx` (Vitest).

## 1. Money rules

- Every amount is `Numeric(12, 2)` in the database and `Decimal` in Python, and is serialised as a string (`"1250.00"`). Floats are never accepted.
- The server computes every total: invoice lines are snapshots, discounts are computed per line, fines are computed by a service, payment totals are the sum of the allocations, and online amounts come from the invoice lines.
- Line balance = `amount − discount_amount − paid_amount − carried_forward_amount`. A CHECK constraint (`not_overpaid`) makes it impossible to go below zero.
- `paid_amount`, `discount_amount` and `carried_forward_amount` are running totals, updated in the same transaction as the rows that justify them (allocations, discount applications, carry-forward). Before any change the lines are locked with `SELECT … FOR UPDATE ORDER BY id` and re-read with `populate_existing`.
- Rounding is `ROUND_HALF_UP` to cents (`fees/calc.py`).
- A payment is one `fee_payments` row plus N `fee_payment_allocations` rows. Payments are never deleted: a reversal sets `status = reversed`, requires a reason, gives the amounts back to the lines, and keeps the receipt.
- Receipt numbers are `"{academic_year.name}/{seq:06d}"` and come from `fee_receipt_sequences`, which is incremented with `INSERT … ON CONFLICT DO UPDATE … RETURNING`. The row lock is held until commit, so numbering is gap-free per academic year: a rolled-back collection does not use up a number (tested). The year used is the school's *current* academic year when the payment is recorded, like a receipt book.
- **Fines:** a typed rule is stored on each structure line and copied onto invoice lines: `none`, `fixed{amount}`, `percentage{percent}` (of the line amount), or `per_day{amount, cap?}`. Every rule except `none` takes `grace_days`.
  - `accrued_fine(as_of)` = the rule's total as of that date, minus fines already posted. It is 0 once the line is settled.
  - Fines become receivables only when they are *posted* as `fine` lines: explicitly with `POST /fee-invoices/{id}/fines`, or automatically when a collection includes `fine_amount`.
  - An accrued fine that is never posted is effectively waived once the principal is paid.
  - The as-of date cannot be in the future.
- **Discounts:** `fixed` or `percentage`. They can be limited to certain fee types, validity dates and `max_uses`, which counts invoice lines across all students; the row is locked while it is checked.
  - The amount is computed per line and capped at what is still unpaid.
  - A discount can be applied to a line only once.
  - Removing a discount gives the amount back to the balance.

## 2. Tables

| Table | Purpose / key constraints |
|---|---|
| `fee_types` | name, code (unique lower among non-deleted), soft delete; delete refused while used |
| `fee_groups` | name unique (lower, non-deleted), soft delete; delete refused while used |
| `fee_structures` | group × academic year × (class **xor** class_section) (CHECK + two partial unique indexes), soft delete |
| `fee_structure_lines` | fee_type, amount > 0, due_date, `fine_rule` JSONB (validated by the `FineRule` union); unique (structure, fee_type) |
| `fee_discounts` + `fee_discount_fee_types` | kind/value (percent ≤ 100 CHECK), validity, max_uses; link table (no rows = all fee types) |
| `fee_invoices` | per enrollment; kind `regular`/`opening_balance`; status `active`/`cancelled`; unique active (enrollment, structure) and (enrollment, carried_from_year) |
| `fee_invoice_lines` | kind `fee`/`fine`/`opening_balance`; snapshot amount/due/fine_rule; running totals; fine lines point to `parent_line_id` |
| `fee_discount_applications` | (line, discount) unique; server-computed amount |
| `fee_receipt_sequences` | one row per academic year, `last_value` |
| `fee_payments` | receipt_no unique, (academic_year, receipt_seq) unique, (provider, provider_payment_id) unique, method, source (`counter`/`online`/`offline`), status, collected_by, reversal fields (CHECK) |
| `fee_payment_allocations` | payment → line, amount > 0, unique (payment, line) |
| `fee_offline_submissions` | bank-slip submissions: requested lines JSONB, slip `files` FK, status, reviewer, `payment_id` unique (CHECK approved ⇒ payment) |
| `fee_reminder_rules` / `fee_reminder_logs` | (kind, days) unique; the log is unique on (rule, line), so there are never duplicate reminders |
| `payment_gateway_settings` | per provider: `is_enabled`, display name. **No secrets** (see §5) |
| `payment_intents` + `payment_intent_lines` | checkout attempts: `public_ref`, server amount/currency, status, provider ids, unique (user, idempotency_key), `fee_payment_id` unique |
| `payment_webhook_events` | unique (provider, event_id): de-duplication and audit of verified webhooks |
| `income_heads` / `expense_heads` | name unique (lower, non-deleted), soft delete, delete refused while used |
| `incomes` / `expenses` | head, name, invoice_no, entry_date, amount > 0, note, attachment (`files`), created_by, soft delete |

There are no Alembic revisions (per the rules); tests build the schema with `create_all`. The coordinator needs to autogenerate a revision for these tables.

## 3. Endpoints (all under `/api/v1`)

Every mutation writes an audit entry. Permissions are shown in brackets.

**Setup**
- `GET/POST /fee-types`, `GET/PATCH/DELETE /fee-types/{id}` [`fees_type`; the list also accepts `fees_master:view` or `fees_discount:view`]
- `GET/POST /fee-groups`, `GET/PATCH/DELETE /fee-groups/{id}` [`fees_group`; the list also accepts `fees_master:view`]
- `GET/POST /fee-structures` (year from `X-Academic-Year`), `GET/PATCH/DELETE /fee-structures/{id}` [`fees_master`]
- `POST /fee-structures/{id}/resync` [`fees_group_assign:edit`]
- `GET/POST /fee-discounts`, `GET/PATCH/DELETE /fee-discounts/{id}` [`fees_discount`]

**Assignment and invoices**
- `POST /fee-assignments/preview` [`fees_group_assign:view`]
- `POST /fee-assignments` [`fees_group_assign:edit`]: idempotent; optional `student_ids`, `class_section_id`, `fee_discount_ids`.
- `GET /fee-invoices` (`student_id`, `class_section_id`, `fee_structure_id`, `status`, `only_due`) and `GET /fee-invoices/{id}?as_of=` [any of `collect_fees:view`, `search_due_fees:view`, `fees_group_assign:view`]
- `DELETE /fee-invoices/{id}` cancels the invoice; refused when it has payments [`fees_group_assign:edit`]
- `POST /fee-invoices/{id}/resync` [`fees_group_assign:edit`]
- `POST /fee-invoices/{id}/discounts` and `DELETE /fee-invoices/{id}/discounts/{application_id}` [`fees_discount_assign:edit`]
- `POST /fee-invoices/{id}/fines` [`collect_fees:add`]

**Collection**
- `GET /fee-collection/students?q=&class_section_id=` [`collect_fees:view`]
- `GET /fee-collection/students/{id}?as_of=` [`collect_fees:view`]
- `POST /fee-payments` [`collect_fees:add`]. Body: `{student_id, method, paid_on?, reference?, note?, allocations:[{line_id, amount, fine_amount}], expected_total?}`.
  - A reference is required for `cheque` and `bank_transfer`; `online` is refused.
  - Errors: `over_allocation`, `fine_exceeds_due`, `unknown_lines`, `future_date`, and 409 `total_mismatch`.
- `GET /fee-payments` (`date_from`, `date_to`, `method`, `source`, `status`, `collector_id`, `student_id`, `q`) and `GET /fee-payments/{id}` [`search_fees_payment:view` or `collect_fees:view`]
- `GET /fee-payments/{id}/receipt?format=pdf|html` (reprint). PDF uses `app.core.pdf`; if WeasyPrint's Pango is missing it returns 503 `pdf_unavailable`, and the UI uses `format=html`.
- `POST /fee-payments/{id}/reverse {reason}` [`collect_fees:delete`]

**Carry forward**
- `POST /fee-carry-forward/preview` [`fees_carry_forward:view`]
- `POST /fee-carry-forward` [`fees_carry_forward:edit`]: creates one opening-balance invoice per student in the target year, marks the source lines `carried_forward_amount`, and is idempotent.

**Reminders**
- `GET /fee-reminders/rules` [`fees_reminder:view`]
- `PUT /fee-reminders/rules` and `POST /fee-reminders/run` [`fees_reminder:edit`]

**Offline bank payments (staff)**
- `GET /offline-payments?status=`, `GET /offline-payments/{id}`, `/slip` (download) and `/slip-url` (signed URL) [`offline_bank_payment:view`]
- `POST /offline-payments/{id}/approve {allocations?, note?}` and `POST /offline-payments/{id}/reject {note}` [`offline_bank_payment:edit`]. Approval takes a row lock and checks the status, so a second approval gets 409 `already_reviewed` and exactly one payment is posted.

**Portal** [student/parent; ownership is checked with `app.core.ownership` and failures return 404; the `fees_collection` module and the `fees` portal feature toggle are checked]
- `GET /portal/fees/students/{sid}/account` and `GET /portal/fees/students/{sid}/payments`
- `GET /portal/fees/payments/{pid}/receipt?format=`
- `GET/POST /portal/fees/students/{sid}/offline-payments`. The POST is multipart: `file`, `amount`, `paid_on`, `reference`, `lines` (JSON `[{line_id, amount}]`), and optional `bank_from`, `bank_account_to`, `note`. The amount must equal the sum of the lines and must not exceed the balances.
- `GET /portal/fees/offline-payments/{id}/slip`
- `GET /portal/fees/gateways`
- `POST /portal/fees/checkout {student_id, provider, line_ids, include_fines, idempotency_key}`
- `GET /portal/fees/checkout/{public_ref}`
- `POST /portal/fees/checkout/{public_ref}/verify`

**Online payments (staff)**
- `GET /payments/gateways` [`payment_method:view`]
- `PATCH /payments/gateways/{provider}` [`payment_method:edit`]; enabling fails with 409 `provider_not_configured` when the credentials are missing.
- `GET /payments/intents` [`search_fees_payment:view` or `online_fees_collection_report:view`]
- `POST /payments/intents/{id}/recheck` [`collect_fees:add`]

**Webhooks (public, signature required, body ≤ 256 KB)**
- `POST /api/v1/payments/webhooks/stripe`
- `POST /api/v1/payments/webhooks/razorpay`
- `POST /api/v1/payments/webhooks/paypal`

Responses: 200 `{status: recorded|duplicate|ignored|unknown_intent|amount_mismatch|…}`, 400 `invalid_signature`/`invalid_payload`, 404 for an unknown provider, 503 when the provider isn't configured.

**Income and expense** (`{kind}` is `income` or `expense`; the plural is `incomes` or `expenses`)
- `GET/POST /{kind}-heads` and `GET/PATCH/DELETE /{kind}-heads/{id}` [`{kind}_head`; the list is also allowed with `{kind}:view` or `search_{kind}:view`]
- `GET /{plural}` (`head_id`, `date_from`, `date_to`, `q`). It returns the page plus `total_amount` for the **whole** filtered set [`{kind}:view` or `search_{kind}:view`].
- `POST /{plural}` [`{kind}:add`]; `GET/PATCH/DELETE /{plural}/{id}` [`view`/`edit`/`delete`]
- `POST /{plural}/attachments` (multipart) [`{kind}:add` or `{kind}:edit`]
- `GET /{plural}/{id}/attachment` and `/attachment-url` [view]

**Reports** (`/finance-reports/...`; every report is JSON, or CSV with `?format=csv`; CSV cells are protected against formula injection)
- `fee-collection` (`date_from`, `date_to`, `method`, `collector_id`, `class_section_id`, `source`, `group_by`: none, method, collector, class, day, fee_type or source) [`fees_collection_report:view`]
- `online-collection`: gateway-verified payments only (`source = online`) [`online_fees_collection_report:view`]
- `daily-collection` [`daily_collection_report:view`]
- `balances` (academic year, `class_id`, `class_section_id`, `as_of`, `only_with_balance`) [any of `balance_fees_report`, `balance_fees_statement`, `balance_fees_report_with_remark`, `search_due_fees`]
- `fee-statement/{student_id}` [`fees_statement:view`]
- `income` and `expense` (by head and date) [`income_report`/`income_group_report`, `expense_report`/`expense_group_report`]
- `income-vs-expense` [both `income_report:view` **and** `expense_report:view`]. Fee collections appear as a separate, labelled figure ("Fee collections (received fee payments, net of reversals)"), plus a monthly breakdown.

**Frontend routes** (nav items flipped to `ready`):
- `/admin/fees/{collect,payments,due,masters,groups,types,discounts,carry-forward,reminders}`
- `/admin/payments/{offline,online}`
- `/admin/income`, `/admin/income/search`, `/admin/income/heads`
- `/admin/expenses`, `/admin/expenses/search`, `/admin/expenses/heads`
- `/admin/reports/finance`
- `/admin/settings/payment-methods`

Assignment is a sheet on the Fees Master page, and discounts and fines are applied from the collect screen.

## 4. Verification flow per provider

The common rules are in `payments/service.py`:
- The intent stores the amount and currency (school `currency_code`) computed on the server.
- `complete()` locks the intent. It records a payment only if all of these hold:
  - the provider status is `succeeded`;
  - the reference or order id matches the intent, with no contradiction;
  - the currency and the amount match exactly.
- Recording goes through `fees.collection.record_payment(strict=False)` under the same line locks. Money that can no longer be allocated, because staff collected the same lines in the meantime, stays on the payment as `unallocated_amount`, visible on the receipt and flagged for review.
- It is idempotent on `payment_intents.fee_payment_id` and on the unique `(provider, provider_payment_id)`; a race on that unique key is caught and reuses the existing payment.
- A mismatch sets `failure_reason`, is audited as `verification_failed`, and records nothing.

| Provider | Return / callback | Webhook |
|---|---|---|
| Stripe | Checkout session. `verify` with `session_id`: the adapter calls `GET /checkout/sessions/{id}` (API lookup). | `Stripe-Signature` is verified with `STRIPE_WEBHOOK_SECRET` (tolerance 300 s). The payment is then re-fetched with `fetch_payment(pi_…)` before anything is recorded. |
| Razorpay | Client-side widget (`client_params` returned). `verify` with `razorpay_order_id`, `razorpay_payment_id` and `razorpay_signature`: HMAC(key_secret, `order|payment`), then `GET /payments/{id}` and an order-id match. | `X-Razorpay-Signature` HMAC with `RAZORPAY_WEBHOOK_SECRET`, deduplicated on `X-Razorpay-Event-Id`, then re-fetched with `GET /payments/{id}`. |
| PayPal | Redirect back with `token`. `verify` first requires the token to equal the intent's order id; the adapter then GETs the order and captures it idempotently when it is `APPROVED`. | Verified through PayPal's `verify-webhook-signature` API (`PAYPAL_WEBHOOK_ID`), then the capture is re-fetched. |

**Reconciliation:** the ARQ cron job `payments.jobs.reconcile_payment_intents` runs every 10 minutes. It re-checks `pending` intents older than 2 minutes, at most 50 checks per intent:
- Stripe: through the session.
- PayPal: through the order (captured when approved).
- Razorpay: only when a payment id is already known (see Requests).
- Intents older than 24 hours become `expired`.

Staff can also trigger a re-check from `/admin/payments/online`.

## 5. Gateway configuration choice

Credentials and webhook secrets come **only from the environment** (`Settings`: `STRIPE_*`, `RAZORPAY_*`, `PAYPAL_*`, `PAYMENT_MODE`). They are never stored in the database or returned by the API.

`payment_gateway_settings` holds only the per-school on/off switch and the display name. A gateway can only be enabled when its credentials are present.

The settings page shows each provider's webhook URL, whether the credentials are configured, whether the webhook secret is set, the mode, and the public key.

This keeps a leaked database dump from being usable to move money. Per-school secrets for multi-tenant setups would need an encrypted secret store; that is out of scope.

## 6. Reminders integration point

`fees.jobs.send_fee_reminders` runs daily at 06:30 as an ARQ cron job. A rule `before N` targets lines due on today + N, and `after N` targets lines due on today − N; only lines with a balance above zero on active invoices are included.

For each rule and line, the job first claims a `fee_reminder_logs` row with `ON CONFLICT DO NOTHING` and commits. It then enqueues the core jobs: `send_email`, with the module template `fees/templates/email/fee_reminder.*`, sent to the guardian and student emails; and `send_sms`, with a plain body, sent to the guardian or student phone. The worst case after a crash is one missed reminder, never a duplicate.

When the platform agent's template system lands, swap the template name and body in `fees/reminders.py`.

## 7. Ported vs deliberately changed from legacy

**Ported**
- Fee types, groups and "masters" (now structures)
- Per-line due date and fines (fixed, percentage, per-day with cap; legacy "cumulative" slabs are replaced by `per_day` with a cap)
- Discounts with a use limit and an expiry date
- Assignment by class or section and by selected students
- Partial and multi-line collection
- Receipts and reprints
- Carry-forward
- Offline bank-slip approval
- Reminders (before/after N days)
- Income and expense with heads, attachments and search
- All the finance reports listed in doc 33 except payroll (HR owns payroll)

**Changed**
- **Ledger:** there is no JSON ledger. Payments and allocations are real rows, with a gap-free global receipt sequence per year (legacy used `deposit_id/inv_no`).
- **Invoice snapshots:** invoices snapshot amounts, so master edits are never retroactive; re-sync is explicit.
- **Server-side money:**
  - Discounts are computed by the server; legacy trusted a free-text amount.
  - Over-allocation is validated as balance plus fine; legacy's `check_deposit` bug is fixed.
  - Group collection re-validates everything; legacy trusted hidden fields.
- **Concurrency:** row locking stops double collection.
- **Payment history:**
  - Payments are never deleted, only reversed with a reason.
  - Un-assigning (cancelling) an invoice that has payments is refused, so payments can never be orphaned.
- **Offline slips:**
  - Approval is idempotent and permission-gated.
  - The portal checks ownership on submissions and slips (fixes the legacy IDOR).
  - The approver can re-allocate, but the total must equal the submitted amount.
- **Permissions:**
  - Every endpoint declares its permission.
  - Report permission keys are corrected: collection uses `fees_collection_report`; income and expense use their own report keys.
- **Online payments:**
  - Completion happens only after server-side verification, with an amount and currency match.
  - The "online" report means gateway-verified only, not counter card/UPI or bank payments.
- **Reports:**
  - Totals are computed in SQL over the whole filtered set, not just the current page.
  - Income vs expense includes fee collections as a separately labelled line.
  - Income and expense entries are soft-deleted, and a head cannot be deleted while entries use it (legacy cascaded and wiped them).
- **Fines and carry-forward:**
  - Fines are receivables only once posted, with a clear as-of date.
  - Carry-forward marks the source lines as carried, so arrears are not counted twice across years.
- **Reminders:** they cover opening-balance lines and are de-duplicated per rule and line (legacy used a hard-coded date for transport and had no dedup).

## 8. Missing / not done

- **Portal frontend** (fee account, checkout redirect/widget, `payment-return` page, bank-slip upload). The portal backend endpoints are done and tested, but `portal-navigation.ts` and the portal pages are Phase 3 and owned by the foundation.
- **Transport and hostel fees:** the transport module doesn't exist yet. Model transport as a fee type or structure for now.
- **Gateway refunds:** reversal marks the payment reversed but does not call the provider (the adapters have no refund API). Refund in the provider dashboard, then reverse here.
- **Notifications to parents on payment, approval or rejection** (`fee_submission` events). This depends on the communications templates.
- **Legacy data migration** from `amount_detail` JSON (Phase 3).
- **Receipt PDF:** it could not be rendered locally because Pango is not installed. The template is exercised through `format=html`, and the PDF path is tested with a stubbed renderer.
- **"Balance fees report with remark":** served by the same balances report; there is no remark column.

## 9. Requests for foundation

1. **Alembic revision** for all the tables in §2.
2. **Validation messages** (`validation` namespace): `invalid_code` ("Use letters, digits, - and _ only.") and `percent_max` ("A percentage cannot exceed 100."). Until they exist the raw key is shown.
3. **`status` namespace and StatusBadge tones:** add `reversed`, `assigned`, `skipped` and `info` (these are currently passed as explicit labels and tones).
4. **API client:** add a blob download helper, `api.download(path) → Blob`. Receipts currently open the HTML version, and binaries use signed URLs.
5. **Razorpay adapter:** add `fetch_order(order_id)`, i.e. `GET /orders/{id}/payments`, so reconciliation can finish Razorpay intents whose browser callback never arrived.
6. **Stripe adapter:** `verify_callback` accepts any `cs_` id. The fees module compares the reference and amount, but the adapter could also check `client_reference_id` itself.
7. **Nav item `report_finance`** includes `payroll_report:view`. Users with only that key see the Finance Reports page as "no access"; payroll reports live with HR. Consider removing that key from this item.
8. **`CORS_ORIGINS`** is parsed as comma-separated text, so `CORS_ORIGINS='["http://localhost:3103"]'` (JSON) does not match the origin, and the preflight returned 400 in my manual run. Either accept JSON or document the CSV form.
9. **Optional:** a school-level `extra["fees"]` setting for the default carry-forward due-date offset. The current default is 30 days after the target year's start date, or after today if that is later.

## 10. Notes

- Docker Desktop was not running during this work, so Postgres and Redis were down. I started Docker and the existing `smartschool-pg` and `smartschool-redis` containers.
- One `ruff format tests/modules` run touched other agents' test folders. It changed formatting only and left no lint changes.
