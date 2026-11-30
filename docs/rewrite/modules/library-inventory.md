# Module report: `library` and `inventory`

Backend: `apps/backend/app/modules/library/` and `apps/backend/app/modules/inventory/`. Tests: `apps/backend/tests/modules/library/` (47 tests) and `apps/backend/tests/modules/inventory/` (28 tests).
Frontend: `apps/frontend/src/features/library/` and `apps/frontend/src/features/inventory/`. Routes are under `src/app/(admin)/admin/library/`, `src/app/(admin)/admin/inventory/`, `src/app/(admin)/admin/reports/{library,inventory}/` and `src/app/(portal)/portal/library/`. The namespaces `library` and `inventory` are in `src/messages/en.json`, and the mocks are in `src/mocks/library-inventory-handlers.ts`.
Functional reference: `docs/42-module-library-inventory.md`.

## Package layout

| Library file | Contents |
|---|---|
| `models.py` | Tables (below) and enums |
| `schemas.py` | Pydantic models, all prefixed `Library…` |
| `repository.py` | Queries only; every search goes through `like_pattern` |
| `calc.py` | Pure functions: due date, overdue days, capped fine, renewal date, lost charge |
| `common.py` | School "today", module toggle, effective policy (defaults until saved), person-name helper, CSV helpers |
| `catalog.py` | Books, copies, copy lookup, CSV import |
| `members.py` | Members, candidates, policies, surrender |
| `loans.py` | Issue, return, renew, lost, fines |
| `reports.py`, `portal.py`, `reminders.py`, `jobs.py`, `widgets.py` | Reports, portal reads, due reminders, cron, dashboard widget |
| `service.py` | Public functions for other modules (`student_open_loans`, `policy`) |
| `router.py` + `routes_*.py` | Endpoints. Admin routes share a dependency that answers `403 module_disabled` while the module is off |

The inventory package has the same shape: `models`, `schemas`, `repository`, `calc`, `common`, `masters` (categories, stores, suppliers, items, pickers), `stock` (ledger posting, stock-in entries, attachments, adjustments, movements), `issues`, `reports`, `service` (`item_stock_total`), `router` + `routes_*`.

## Tables (no Alembic revision; tests use `create_all`)

| Table | Purpose and key constraints |
|---|---|
| `library_books` | A catalogue title: title, author, publisher, ISBN, subject, rack, price `Numeric(12,2)`, acquired_on, description, is_active. Soft delete. Unique `lower(isbn)` among live books |
| `library_book_copies` | One physical copy: accession_no (unique, case-insensitive), barcode (unique when set), status `available/issued/lost/damaged/withdrawn`, price, note |
| `library_policies` | One row per member type: max_books, loan_days, max_renewals, fine_per_day, max_fine (NULL means no cap), card_prefix. CHECKs on ranges. Defaults apply until a row is saved |
| `library_members` | Student or staff member: card_no (unique among live members), is_active (suspend), joined_on. CHECK on the type/target pair. One live membership per student and per staff member. Surrender is a soft delete |
| `library_loans` | One copy lent to one member: issued_on, due_on, returned_on, status `issued/returned/lost`, renew_count, issued_by/closed_by. CHECKs: due ≥ issue, return ≥ issue, open ⇔ no return date. **Partial unique index: one open loan per copy** |
| `library_fines` | Charge on a loan: reason `overdue/lost/damaged`, days_overdue, amount (> 0), status `unpaid/paid/waived`, settled_on/by, note. Unique (loan_id, reason) |
| `inventory_categories`, `inventory_stores`, `inventory_suppliers` | Masters, soft delete, unique lower(name) (and store code) among live rows |
| `inventory_items` | category, name (unique per category), unit, reorder_level (≥ 0), is_active |
| `inventory_stock_entries` | Stock-in: item, store, supplier (optional), quantity > 0, unit_price, total_amount (computed on the server), entry_date, reference, attachment `files.id`. Soft delete means reversed |
| `inventory_issues` | Items issued to staff, a student or a department: quantity, returned_quantity (0..quantity), expected_return_on, returned_on, status `issued/returned/cancelled`. CHECK: exactly one target matching recipient_type |
| `inventory_stock_movements` | **The ledger**: item, store, type `in/issue/return/adjustment`, signed quantity (CHECK on the sign per type), date, links to the entry or issue, note, created_by |
| `inventory_stock_balances` | One row per (item, store): the lock row plus a cached ledger sum. `CHECK quantity >= 0` |

All foreign keys are `ON DELETE RESTRICT`.

## Endpoints (`/api/v1`)

**Library.**
- **Books** (`book:*`):
  - `GET /library/books` (q searches title, author, publisher, ISBN, subject and accession/barcode; filters `subject`, `is_active`, `available_only`), `GET /library/books/subjects`.
  - `POST /library/books` (with `copy_count` or `accession_numbers`), `GET|PATCH|DELETE /library/books/{id}`.
  - `POST /library/books/{id}/copies`, `PATCH|DELETE /library/copies/{id}`.
- **Copy lookup:** `GET /library/copies/lookup?code=` (`book_issue_return:view` or `book:view`).
- **Import** (`book_import:view` / `book_import:add`): `GET /library/books/import/template` and `POST /library/books/import` (multipart `file`, `dry_run`).
- **Policies:** `GET /library/policies` (any member or desk view) and `PUT /library/policies/{student|staff}` (`book_issue_return:edit`).
- **Members:**
  - `GET /library/members` (issue desk, `book_issue_return:view`).
  - `GET|POST /library/members/students` (`library_member_student:view|add`, `class_section_id` filter through the year's enrollments) and `GET|POST /library/members/staff` (`library_member_staff:view|add`).
  - `GET /library/members/student-candidates` and `GET /library/members/staff-candidates`.
  - `GET /library/members/{id}`: member card, borrowing rules, `can_borrow` and `blocked_reason`.
  - `PATCH /library/members/{id}` (card no., suspend or reactivate; needs the type's `add`, because there is no `edit` action).
  - `DELETE /library/members/{id}`: surrender, which needs the type's `delete`.
- **Loans** (`book_issue_return`):
  - `GET /library/loans` (filters `status`, `member_id`, `book_id`, `member_type`, `overdue`), `GET /library/loans/{id}`.
  - `POST /library/loans` (`add`; `copy_id` or `code`).
  - `POST /library/loans/{id}/return|renew|lost` (`edit`).
- **Fines:** `GET /library/fines`, then `POST /library/fines/{id}/pay|waive` (`edit`).
- **Reports** (JSON `Page`, or the whole filtered list with `?format=csv`): `/library/reports/issued` (`book_issue_report`), `/due` (`book_due_report`, `overdue_only`), `/history` (`book_issue_return_report`, `status`), `/inventory` (`book_inventory_report`).
- **Portal** (`require_portal_user` plus ownership; module and the portal `library` feature are checked):
  - `GET /portal/library/students/{id}/summary`;
  - `GET /portal/library/students/{id}/loans?scope=current|all`;
  - `GET /portal/library/students/{id}/fines`;
  - `GET /portal/library/catalog` (availability only).

**Inventory** (all routes return `403 module_disabled` while the module is off).
- **Masters:** `GET|POST /inventory/categories|stores|suppliers` and `PATCH|DELETE /inventory/<kind>/{id}` (`item_category`, `item_store`, `item_supplier`).
- **Items** (`item:*`):
  - `GET|POST /inventory/items` (quantity from the ledger, `low_stock` flag and filter), `GET|PATCH|DELETE /inventory/items/{id}`.
  - `GET /inventory/items/{id}/stock` (per store) and `GET /inventory/items/low-stock` (`item:view`, `item_stock:view` or `stock_report:view`).
- **Pickers:** `GET /inventory/lookups`, `GET /inventory/item-options?store_id=&in_stock_only=` and `GET /inventory/recipients?kind=staff|student|department` (`issue_item:view|add`).
- **Stock** (`item_stock`):
  - `GET|POST /inventory/stock-entries`, `GET|PATCH /inventory/stock-entries/{id}`.
  - `DELETE /inventory/stock-entries/{id}` reverses the entry.
  - `POST|GET|DELETE /inventory/stock-entries/{id}/attachment`: upload with `add` or `edit` (replacing needs `edit`), download with a `Content-Disposition` header.
  - `POST /inventory/stock-adjustments` (`edit`) and `GET /inventory/movements` (the ledger).
- **Issues** (`issue_item`): `GET|POST /inventory/issues`, `GET /inventory/issues/{id}`, `POST /inventory/issues/{id}/return` (`edit`, partial allowed) and `DELETE /inventory/issues/{id}` (`delete`, cancel).
- **Reports:** `/inventory/reports/stock` (`stock_report`), `/stock-in` (`add_item_report`), `/issues` (`issue_item_report`), each with `?format=csv`.

**Dashboard widget:** `library_overview_widget` (bar chart). Series are `available`, `issued`, `overdue` and `lost_or_damaged`, and `value` is the number of copies in circulation.

**Job:** `send_library_due_reminders` runs every day at 07:15 (`jobs.py`).

## Business rules

- **Issue:**
  - The member row is locked, then the copy row (`SELECT … FOR UPDATE`).
  - Under the lock the service checks that:
    - the membership is active and the student or staff record is active;
    - the title is in circulation and the copy is `available`;
    - the member's open loans are below `max_books`;
    - the member does not already hold a copy of the same title.
  - The issue date is the school's today. The due date defaults to issue date + `loan_days` and cannot be in the past.
  - The partial unique index (one open loan per copy) is the database backstop.
  - Tested with two real sessions: the last copy, and the borrowing limit.
- **Return:**
  - The loan and copy rows are locked.
  - The return date defaults to today. It cannot be in the future or before the issue date.
  - The overdue fine is `days late × fine_per_day`, capped at `max_fine`, using the member type's current policy, and is computed on the server.
  - A damaged return sets the copy to `damaged` and can add a damage fine.
  - Returning twice gives `409 loan_closed`, and `UNIQUE(loan, reason)` prevents a double fine.
- **Renew:** allowed while the loan is open, not overdue, and below `max_renewals`. The new due date is the later of the due date and today, plus `loan_days`.
- **Lost:** the copy becomes `lost` (out of circulation). The overdue fine up to the report date is charged, plus a replacement charge (the given amount, else the copy price, else the book price).
- **Fines** are library records, settled in the library as paid or waived (a waive needs a reason). Nothing is posted into fees.
- **Availability** is the number of copies in `available`. The total excludes lost and withdrawn copies.
- **Deletes:**
  - A book is soft deleted, refused while a copy is on loan.
  - A copy is hard deleted only without loan history; otherwise mark it withdrawn.
  - Surrender is refused while books are out or fines are unpaid; history is kept.
  - Inventory masters and items are soft deleted, refused while they have items, stock history or entries ("deactivate instead").
- **Card and accession numbers:** given, or generated as `<card_prefix><id:05d>` or `A<id:06d>` (a suffix is added on collision). Both are unique and case-insensitive.
- **CSV import** checks headers against a fixed list (never used as column names; unknown ones are reported) and validates every row (title, price, date, ISBN, copies, duplicate ISBN or accession numbers within the file and in the database). It is all-or-nothing, has a dry run, a 2 MB / 2000-row limit and needs UTF-8.
- **Inventory ledger:**
  - Every change posts one movement through `stock.post_movement`. It inserts or locks the item/store balance row (`FOR UPDATE`), re-reads the ledger sum, refuses to go below zero (`409 insufficient_stock` with `available`/`requested`) and updates the cached balance.
  - Stock is per store.
  - Reversing a stock entry or cancelling an issue adds a counter-movement; nothing is deleted from the ledger.
  - The issue document and its movement share a savepoint, so a refused issue leaves nothing behind.
  - Concurrency is tested with two sessions.
- **Stock entries:**
  - `total_amount = qty × unit_price` is computed on the server.
  - Item, store and quantity are fixed after creation: reverse the entry and enter it again.
  - A date change moves the entry's ledger row with it.
  - Attachments go through `files.service.save_upload` (pdf, image, office documents; sniffed and size-checked).
- **Reports:**
  - The stock report computes opening, in, issued, returned, adjusted and closing from the ledger for one consistent period (the legacy report mixed time bases).
  - CSV cells are protected against formula injection.
- **Low stock:** `reorder_level > 0` and total stock ≤ reorder level.
- **Due reminders** (`reminders.py`):
  - A loan due tomorrow gets one reminder.
  - An overdue loan gets one on day 1 and then every 7 days.
  - Recipients are the student and guardians, or the staff member.
  - Messages go through `notify_safely` with a per-loan, per-day dedupe key.
  - The `library_due` event does not exist yet (see Requests). Until it does, the job only counts the loans and logs `library_due_event_missing`. A test registers the event temporarily and checks that messages are sent once.

## Ported vs changed

| Legacy | Rewrite |
|---|---|
| `books.qty` edited by hand | Individual copies with unique accession numbers and barcodes; status per copy |
| No fines, limits, renewal or lost status | Per-member-type policy, server-side fines with paid/waived, renewals, lost/damaged |
| Availability check then insert, no lock (Q-L7, Q-I5) | Row locks plus a DB unique index or a non-negative balance CHECK; concurrency tests |
| SQL injection in availability and reports (Q-L2–4, Q-I2, Q-I12) | ORM queries, escaped LIKE, whitelisted sort |
| Missing permission checks, student-side book CRUD (Q-L1, Q-L5, Q-L8, Q-I3, Q-I6, Q-L13) | Every endpoint declares a permission; issue needs `add` and return needs `edit`; portal is read-only |
| Surrender deletes the issue history (Q-L6); cascading deletes (Q-I4) | Soft delete, refused while referenced, history kept |
| Inverted `is_returned` flag (Q-I1) | Explicit status enums |
| Negative issue or adjustment quantities possible (Q-I5, Q-I7) | Validated, signed only through adjustments, never below zero |
| CSV headers used as column names | Fixed column list, per-row validation report |
| Issue to staff only; stock not per store | Staff, students or departments; stock per store; partial returns |
| Return overwrites the planned date (Q-I11) | `expected_return_on` and `returned_on` are separate |
| Module toggle not enforced in controllers | `403 module_disabled` on every admin route; portal checks the module and the feature |

## Frontend

- **Library:**
  - `/admin/library/books` and the book page `/admin/library/books/[bookId]` (copies: add, edit, delete). Import is a dialog on the books page.
  - `/admin/library/issue-return`: issue dialog with copy lookup, plus Loans (return, renew, lost), Fines (pay, waive) and Borrowing rules tabs.
  - `/admin/library/members/students|staff`: members, plus "Add members" from candidates.
  - `/admin/library/members/[memberId]`: member card, loans, fines, issue.
- **Inventory:** `/admin/inventory/categories|stores|suppliers|items`, `/admin/inventory/stock` (stock in with attachment, low stock, ledger, adjust) and `/admin/inventory/issues`.
- **Reports:** `/admin/reports/library` and `/admin/reports/inventory`, with tabs per permitted report and a CSV button.
- **Portal:** `/portal/library` shows the card summary, books with due dates and overdue fine so far, fines, and a catalogue search (availability only).
- **Navigation:** the 12 nav items and the portal `library` item are flipped to `ready`.
- **Vitest:** `library.test.tsx` (issue/return dialogs, helpers, portal page on mocks) and `inventory.test.tsx` (schemas, status badge, items page on mocks).

## Edits outside my packages

- `src/messages/en.json`: added the `library` and `inventory` namespaces.
- `src/mocks/handlers.ts`: one import and one spread (`libraryInventoryHandlers`).
- `src/config/navigation.ts` and `src/config/portal-navigation.ts`: status flips only.
- No backend edits outside `library` and `inventory`. The modules use public functions only: `dashboard.service.school_today`, `settings.service.is_module_enabled` / `effective_portal`, `files.service.save_upload` / `file_response`, and `communications.notify.notify_safely` / `recipients`.
- **Possible side effect:** once, `uv run ruff check --fix` was run on all of `tests/modules`, which may have applied at most 2 safe autofixes (import sorting) to other agents' in-progress test files.

## Remaining gaps

- No reservation or hold queue, and no barcode/label PDF printing.
- Fines are settled only inside the library; there is no posting to fees or income. That is by design, and could become an optional hook later.
- Inventory quantities are integers, and there is no stock valuation (FIFO or average).
- There is no stock transfer between stores; use two adjustments.
- Reports return pages. CSV export is capped at 20,000 rows.
- The due reminders send nothing until the `library_due` event exists.
- Not run manually against the dev database: it has no tables for these modules until the coordinator's migration.

## Requests

1. **Communications:** add the event `library_due`, with variables `member_name`, `student_name`, `book_title`, `accession_no`, `issued_on`, `due_date`, `days_overdue`, `fine_amount`, `currency`, `reminder_kind` (`due_soon`/`overdue`), audiences student, guardian and staff, and default channels email and in-app. The job starts sending as soon as the event is registered.
2. **Migration:** generate a revision for the 13 tables above.
3. **Dashboard messages:**
   - `dashboard.widgets.library_overview_widget` = "Library overview";
   - `dashboard.series.available` / `issued` / `overdue` / `lost_or_damaged` (until then the raw labels are shown).
4. **Data migration notes:**
   - expand each legacy `books.qty` into copies (accession numbers from `book_no`);
   - `libarary_members` → `library_members` (card numbers generated where blank);
   - `book_issues` → `library_loans`;
   - legacy `item_stock` rows → stock entries plus `in` movements;
   - `item_issue` → `inventory_issues` (note the inverted `is_returned`) plus `issue`/`return` movements;
   - recompute `inventory_stock_balances` from the ledger.
