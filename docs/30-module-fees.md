# 30 — Fees Collection Module

> Scope: fee setup (types, groups, masters, fines, discounts), assignment to students, collection (offline counter, partial, group/bulk), receipts/printing, carry-forward, offline bank-payment approval, fee reminders (cron), and how transport fees plug in.
> Online payment of fees by students/parents is covered in [32-payment-gateways.md](32-payment-gateways.md). Fee reports are in [33-finance-reports.md](33-finance-reports.md).
>
> Paths below are relative to `application/`. Line numbers refer to the code as it stands (CodeIgniter 3.1.13, Smart School by QDOCS). Where behaviour is inferred rather than traced end-to-end it is marked **(unverified)**.

---

## 1. Concepts and data model

Smart School has **two** fee implementations in the code base:

| Generation | Status | Controllers | Tables |
|---|---|---|---|
| **Legacy** ("fee category / fee master / student_fees") | Dead / partially broken. Tables `feecategory` is **not** in `controllers/install/database.sql`; `views/feemaster/` does not exist. | `controllers/Feecategory.php`, `controllers/Feemaster.php`, `controllers/Feetype.php`, parts of `controllers/Studentfee.php` (`create`, `edit`, `delete`, `view`, `reportbyclass`) and `controllers/user/Studentfee.php` | `feemasters`, `student_fees`, `feecategory` (missing) |
| **Current** ("fee group / fee type / fees master / deposit JSON") | Live | `controllers/admin/Feegroup.php`, `admin/Feetype.php`, `admin/Feemaster.php`, `admin/Feediscount.php`, `admin/Feesforward.php`, `admin/Feereminder.php`, `admin/Offlinepayment.php`, `controllers/Studentfee.php` (collection) | see below |

All models used by both are autoloaded for every `Admin_Controller` in `core/MY_Controller.php:19`.

### 1.1 Current fee schema (from `controllers/install/database.sql`)

```
fee_groups (id, name, is_system, nature, is_active)                 -- global, not session-scoped
feetype    (id, type, code, is_system, feecategory_id*, session_id*, student_session_id*, nature)
fee_session_groups (id, fee_groups_id, session_id)                   -- "this group exists in session X"
fee_groups_feetype (id, fee_session_group_id, fee_groups_id, feetype_id, session_id,
                    amount DECIMAL(10,2), due_date,
                    fine_type ENUM-like: none|fix|percentage|cumulative,
                    fine_percentage, fine_amount, fine_per_day)      -- the "Fees Master" line
cumulative_fine (id, overdue_day, fine_amount, fee_groups_feetype_id, fee_session_group_id)

student_fees_master (id, student_session_id, fee_session_group_id, is_system, amount)
                                                                     -- "student X is assigned group Y"
student_fees_deposite (id, student_fees_master_id, fee_groups_feetype_id,
                       student_transport_fee_id, amount_detail TEXT/JSON)
                                                                     -- ONE row per (student, fee line); all payments live in JSON
student_applied_discounts (id, student_fees_deposite_id, student_fees_discount_id, date,
                           invoice_id, sub_invoice_id)
fees_discounts (id, session_id, name, code, type fix|percentage, percentage, amount,
                discount_limit, expire_date)
student_fees_discounts (id, student_session_id, fees_discount_id, status assigned|applied, payment_id)
fees_reminder (id, reminder_type before|after, day, is_active)       -- 4 seeded rows
offline_fees_payments (id, invoice_id, student_session_id, student_fees_master_id,
                       fee_groups_feetype_id, student_transport_fee_id, payment_date, bank_from,
                       bank_account_transferred, reference, amount, submit_date, approve_date,
                       attachment, reply, approved_by, is_active 0|1|2)
student_fees_processing (id, gateway_ins_id, fee_category, student_fees_master_id,
                         fee_groups_feetype_id, student_transport_fee_id, amount_detail)
                                                                     -- pending online payments (see doc 32)
transport_feemaster (id, session_id, month, due_date, fine_amount, fine_type, fine_percentage)
student_transport_fees (id, transport_feemaster_id, student_session_id, route_pickup_point_id)
fee_receipt_no (id, payment)                                          -- unused (only Admin_model::addReceipt, no caller)
```
(* columns present but not meaningfully used by the current flow.)

Money columns are `float(10,2)` almost everywhere (only `fee_groups_feetype.amount` is `decimal`). Rounding drift is possible in aggregates.

### 1.2 The `amount_detail` JSON ledger (most important quirk)

There is **no payments table**. Every payment against one fee line of one student is appended into the JSON column `student_fees_deposite.amount_detail`:

```json
{
  "1": {"amount":"500.00","amount_discount":"0","amount_fine":"0","date":"2025-04-10",
        "description":"...","collected_by":"Admin(9000)","payment_mode":"Cash",
        "received_by":"1","inv_no":1},
  "2": {...}
}
```

- **Receipt / invoice number** = `student_fees_deposite.id` + `/` + JSON key (`inv_no`, a.k.a. `sub_invoice_id`). e.g. `12/2`. See `Studentfeemaster_model::fee_deposit` (`models/Studentfeemaster_model.php:591-660`), which computes `inv_no = max(array_keys($a)) + 1`.
- Online payments add gateway fields such as `transaction_id` / `payment_mode` = gateway name (see doc 32).
- Consequences:
  - Reports must `json_decode` and loop in PHP; date-range filtering happens in PHP, not SQL (`findObjectById` etc., `Studentfeemaster_model.php:900-950`).
  - **Race condition**: read-modify-write of the JSON without row locking. In `fee_deposit` the `SELECT` happens *before* `trans_start()` (`:602` vs `:605`); two concurrent collections for the same fee line (e.g. counter + gateway callback) can overwrite each other or reuse the same `inv_no`.
  - Deleting a payment removes the key from JSON (hard delete, no void trail; only the audit log line from `MY_Model::log`). `Studentfee_model::remove` (`models/Studentfee_model.php:74-113`); if the JSON becomes empty the deposit row itself is deleted.
  - Receipt numbers are per fee line, not globally sequential — not suitable where statutory sequential receipt numbering is required.

### 1.3 Session scoping

- `fee_groups` and `feetype` are global master data.
- `fee_session_groups` + `fee_groups_feetype` bind a group and its amounts/due dates to one academic **session** (`session_id = current session` at save, `admin/Feemaster.php:90`).
- Assignment is per `student_session_id` (student-in-a-session), so a promoted student gets a new `student_session` and must be re-assigned; arrears come across only via **Fees Carry Forward** (§6).

---

## 2. Setup screens

| Screen | URL | Controller → Model → Table | RBAC key |
|---|---|---|---|
| Fees Type | `admin/feetype` (+`/edit/{id}`, `/delete/{id}`) | `admin/Feetype.php` → `Feetype_model` → `feetype` | `fees_type` (view/edit/delete checked `:17,:52,:62`) |
| Fees Group | `admin/feegroup` | `admin/Feegroup.php` → `Feegroup_model` → `fee_groups` | `fees_group` (`:17,:50,:59`). `remove` refuses system groups (`Feegroup_model.php:44` `is_system=0`) |
| Fees Master | `admin/feemaster` (list+add), `admin/feemaster/save_data` (AJAX), `/edit/{id}`, `/edit_data`, `/delete/{id}`, `/deletegrp/{id}`, `/remove_row` | `admin/Feemaster.php` → `Feesessiongroup_model`, `Feegrouptype_model` → `fee_session_groups`, `fee_groups_feetype`, `cumulative_fine` | `fees_master` — **only** `delete` (`:128`) and `edit` (`:147`) check it. `index`, `save_data`, `edit_data`, `deletegrp`, `remove_row` have **no RBAC check** |
| Assign fees to students | `admin/feemaster/assign/{fee_session_group_id}` → POST `studentfee/addfeegroup` | `Studentfeemaster_model::add/delete` → `student_fees_master` | `fees_group_assign` on the page (`admin/Feemaster.php:268`); the save endpoint `Studentfee::addfeegroup` (`controllers/Studentfee.php:803`) has **no RBAC check** |
| Fees Discount | `admin/feediscount`, `/edit/{id}`, `/delete/{id}` | `admin/Feediscount.php` → `Feediscount_model` → `fees_discounts` | `fees_discount`; `delete` (`:16`) has **no check** |
| Assign discount | `admin/feediscount/assign/{id}` → `admin/feediscount/studentdiscount` | `Feediscount_model::allotdiscount/deletedisstd` → `student_fees_discounts` | `fees_discount_assign` |
| Fees Carry Forward | `admin/feesforward` | `admin/Feesforward.php` → `Studentfeemaster_model::addPreviousBal` | `fees_carry_forward` |
| Fees Reminder settings | `admin/feereminder/setting` | `admin/Feereminder.php` → `Feereminder_model` → `fees_reminder` | `fees_reminder` (view only; save is unguarded beyond view) |
| Offline bank payments | `admin/offlinepayment`, `/getlist`, `/getpayment`, `/update`, `/download/{id}` | `admin/Offlinepayment.php` → `OfflinePayment_model` | `offline_bank_payments` on `index` only (`:19`); `update` (approve/reject) has **no RBAC check** (`:152`) |
| Transport fees master | `admin/transport/feemaster` | `admin/Transport.php:18` → `Transportfee_model` → `transport_feemaster` | `transport_fees_master` |

RBAC permission rows for group 2 "Fees Collection" are seeded at `controllers/install/database.sql:2546-2601,2645,2765` (`collect_fees`, `fees_carry_forward`, `fees_master`, `fees_group`, `fees_group_assign`, `fees_type`, `fees_discount`, `fees_discount_assign`, `search_fees_payment`, `search_due_fees`, `fees_reminder`, `offline_bank_payments`).

### 2.1 Fees Master line (fee_groups_feetype)

`admin/Feemaster::save_data` (`controllers/admin/Feemaster.php:33-120`):

- Validates `feetype_id`, `amount` (numeric), `fee_groups_id` must not already contain that fee type in the current session (`Feesessiongroup_model::valid_check_exists`, `models/Feesessiongroup_model.php:185`).
- `Feesessiongroup_model::add` (`:16`) finds or creates the `fee_session_groups` row for (group, current session) and inserts the `fee_groups_feetype` line.
- Amounts are converted from the logged-in user's display currency to base currency with `convertCurrencyFormatToBaseAmount()` (`:74,:88`). **Cumulative slab amounts (`overdue_fine[]`) are not converted** (`:106-111`) — inconsistent when a non-base currency is selected.
- **Amount changes are retroactive**: dues are always computed live from `fee_groups_feetype.amount`; editing a master after collection changes every student's balance.

### 2.2 Fine (late fee) rules

`fine_type` per fee line (radio `account_type` in `views/admin/feemaster/feemasterList.php`):

| fine_type | Stored | Applied when | Computation (server) |
|---|---|---|---|
| `none` | – | never | 0 |
| `fix` | `fine_amount` | today > `due_date` | `fine_amount` (one-off) |
| `percentage` | `fine_percentage` **and** `fine_amount` (pre-computed in browser JS from amount × %, `feemasterList.php:325-345`) | today > `due_date` | uses stored `fine_amount` — the % is not re-applied if the amount changes later unless the master is re-saved |
| `cumulative` | slabs in `cumulative_fine (overdue_day, fine_amount)`; flag `fine_per_day` | days overdue > slab day | `Customlib::get_cumulative_fine_amount` (`libraries/Customlib.php:2252-2300`): if `fine_per_day=1`, each slab's amount × days in that slab band, summed; else the fine of the last slab whose `overdue_day` < days overdue |

Implementation for the admin collect dialog: `Studentfee::getStuFeetypeBalance` (`controllers/Studentfee.php:930-985`): `fine outstanding = computed fine − fines already paid`.

Quirks:
- Cumulative slab query has **no `ORDER BY`** (`Studentfeemaster_model.php:1391-1398`); the band logic assumes ascending `overdue_day`. Slabs entered out of order give wrong fines.
- Fines are **not** stored as a receivable; they are computed on the fly and are only recorded when paid (`amount_fine` in JSON). Fine is never included in carry-forward.
- Transport fine (`getStudentTransportFeetypeBalance`, `:897-927`) ignores `fine_type`; it uses `fine_amount` if `fine_percentage` is NULL, else percentage of the fee (`:911`), and returns `abs(paid_fine − fine)` (`:925`) — the `abs()` means over-paid fine shows as still due.

### 2.3 Discounts

- Master: `fees_discounts` with `type` `fix` (amount) or `percentage`, `discount_limit` ("number of use count"), optional `expire_date` (`admin/Feediscount.php:22-69`).
- Assignment to students: `student_fees_discounts` (`status` = `assigned`).
- At collection time, the "Collect Fees" dialog lists discounts not yet exhausted: `Feediscount_model::getDiscountNotApplied` (`models/Feediscount_model.php:225-231`) — remaining = `discount_limit − COUNT(student_applied_discounts)` per student assignment, and not expired.
- The cashier ticks discounts; **the discount amount is calculated in browser JS and posted as a free-text `amount_discount`** (`views/studentfee/_getBalanceFee.php:78,122`). The server does **not** re-derive it from the ticked discounts; it only records which discounts were ticked in `student_applied_discounts` (`Studentfeemaster_model.php:615-621`). A cashier can therefore enter any discount amount.
- Legacy "apply discount to a payment id" path: `admin/feediscount/applydiscount` sets `status=applied, payment_id` (`admin/Feediscount.php:215-243`); `studentfee/deleteStudentDiscount` reverts it (`controllers/Studentfee.php:339`, **no RBAC**).
- SQL injection risk: `getDiscountNotApplied` interpolates `$student_session_id` unescaped (`Feediscount_model.php:227`) and is reached from POST `student_session_id` in `Studentfee::getBalanceFee` (`controllers/Studentfee.php:858-861`). Authenticated staff only, but still exploitable.

---

## 3. Assigning fees to students

Paths that create `student_fees_master` rows:

1. **Fees Master → Assign** (`admin/feemaster/assign/{id}`) — search by class/section/category/gender/RTE (`Studentfeemaster_model::searchAssignFeeByClassSection`, `:22`), tick students, POST to `studentfee/addfeegroup` (`controllers/Studentfee.php:803-839`). Ticked → `add()` (idempotent, `:70-85`); unticked-but-listed → `delete()` (`:205-210`).
2. **Student admission / edit** — `controllers/Student.php:774` and `:1693` call `assign_bulk_fees()` (`Studentfeemaster_model.php:87-106`) with the selected fee groups; groups removed on edit are deleted.
3. **Carry forward** — creates `is_system=1` rows (see §6).

**Business-rule gap**: un-assigning (paths 1 and 2) deletes `student_fees_master` rows **without checking for existing deposits**. `student_fees_deposite` rows are left orphaned; reports that `INNER JOIN student_fees_master` then silently drop those collections.

`Studentfeemaster_model::unassignfees` (`:1377-1389`) deletes a `fee_groups`, `fee_session_groups` row and *all `feetype` rows for a student_session_id* — no caller found in `controllers/` (**unverified** – may be used by an add-on).

---

## 4. Collecting fees at the counter

### 4.1 Screens

| Action | URL | Method | RBAC |
|---|---|---|---|
| Search student | `studentfee` → `studentfee/search`, `studentfee/ajaxSearch` | `Studentfee::index/search/ajaxSearch` | `collect_fees:can_view` on index |
| Student fee card | `studentfee/addfee/{student_session_id}` | `Studentfee::addfee` (`:384-428`) loads `getStudentFees`, transport fees, discounts, processing (pending gateway) fees | `collect_fees:can_view` |
| Balance for one line (modal) | `studentfee/getBalanceFee` (POST) | `:841-895` | none |
| **Save single payment** | `studentfee/addstudentfee` (POST, AJAX) | `:537-661` | **none** |
| Collect several lines at once | `studentfee/getcollectfee` → `studentfee/addfeegrp` | `:350-382`, `:1033-1149` | **none** |
| Revert a payment | `studentfee/deleteFee` (POST `main_invoice`,`sub_invoice`) | `:325-337` → `Studentfee_model::remove` | `collect_fees:can_delete` |
| Pending online payments | `studentfee/getProcessingfees/{id}` | `:430-454` | `collect_fees:can_add` |
| Search a payment by receipt | `studentfee/searchpayment` | `:769-801` | `search_fees_payment` |
| Due-fee search | `studentfee/feesearch` | `:129-274` | `search_due_fees` |

Because `addstudentfee` and `addfeegrp` perform no privilege check, **any logged-in staff role** (e.g. a teacher) can post a fee payment if they know the endpoint — the only gate is `Admin_Controller` authentication.

### 4.2 Single-line collection (`addstudentfee`)

1. Validation: `amount` numeric + `callback_check_deposit`; `amount_discount`, `amount_fine` numeric; `payment_mode`, `date` required (`:539-545`).
2. `check_deposit` (`:987-1022`) recomputes the line balance server-side (`getStuFeetypeBalance` / `getStudentTransportFeetypeBalance`) and rejects if `amount − amount_discount > balance`.
   - **Bug**: the balance formula is `due − (paid + discount)` but the check uses `amount − discount` (`:998`). A cashier can post `amount = balance` plus any discount, i.e. over-settle the line. Fine is not validated at all.
   - The comparison is `convertBaseAmountCurrencyFormat(balance) < deposit` (display currency vs the raw POST, which is also display currency) — consistent, but the saved values are converted to base (`:569-571`).
3. Builds `amount_detail` entry: `amount`, `amount_discount`, `amount_fine`, `date`, `description`, `collected_by` = "username(employee_id)", `payment_mode` (Cash/Cheque/DD/bank_transfer/UPI/card – free text from the form), `received_by` = staff id (`:568-577`).
4. `fee_category` = `fees` or `transport`; for transport the master/feetype ids are nulled and `student_transport_fee_id` is used (`:591-600`).
5. `Studentfeemaster_model::fee_deposit()` appends to JSON, inserts `student_applied_discounts` for ticked discount ids, returns `{invoice_id, sub_invoice_id}` (`models/Studentfeemaster_model.php:591-660`).
6. If `action=print`, renders receipt HTML (`print/printFeesByName`, or thermal variant if the `thermal_print` add-on is active; transport → `print/printTransportFeesByName`) (`:618-648`).
7. Notification `mailsmsconf->mailsms('fee_submission', …)` (`:656`) — e-mail / SMS / mobile-app push to guardian per the `notification_setting` row `fee_submission` (seed `database.sql:2164`). Recipients come from **POSTed** `guardian_phone`, `guardian_email`, `parent_app_key` (`:608-611`), not from the DB.

**Partial payment** is simply multiple JSON entries against the same line; the line is "paid" when `Σamount + Σdiscount ≥ due`. Status labels (Paid / Partial / Unpaid) are computed in views.

**Edge case**: if `fee_category` is neither `fees` nor `transport` (or `transport` with id 0), `fee_deposit` applies **no WHERE clause** before `$this->db->get('student_fees_deposite')` (`Studentfeemaster_model.php:593-602`) and will append the payment to the first deposit row in the table. The UI always sends a valid category, but the endpoint trusts the POST.

### 4.3 Multi-line ("Collect Selected") collection (`addfeegrp`)

- `getcollectfee` renders the selected lines with **hidden inputs** containing the computed amount due and fine (`views/studentfee/getcollectfee.php:186-192`).
- `addfeegrp` posts those hidden values straight into `amount_detail` (`controllers/Studentfee.php:1060-1069`): no balance re-check, no currency conversion, `amount_discount` forced to 0. Tampering the hidden fields changes what is recorded.
- Saved via `fee_deposit_collections()` (`models/Studentfeemaster_model.php:1089-1144`) — **not wrapped in a DB transaction**, unlike `fee_deposit`.
- One `fee_submission` notification with `send_type='group'` summarising all lines (`controllers/Studentfee.php:1128-1143`).

### 4.4 Receipts and printing

| Endpoint | Purpose |
|---|---|
| `studentfee/printFeesByName` (POST `main_invoice`, `sub_invoice`, `fee_category`) | One receipt (`:663-702`) |
| `studentfee/printFeesByGroup` | All payments of one fee line (`:704-735`) |
| `studentfee/printFeesByGroupArray` (POST JSON `data`) | Multi-line statement (`:737-767`) |

Views in `views/print/` (`printFeesByName.php`, `printFeesByGroup.php`, `printFeesByGroupArray.php`, transport and thermal variants). Header/footer from Print Header-Footer settings (`admin/print_headerfooter`). None of the print endpoints check RBAC.

The student/parent portal prints its own receipts via `user/user/...` (see doc 32 for online payment receipts).

---

## 5. Transport fees integration

- **Setup**: `admin/transport/feemaster` defines, per session, one row per month in `transport_feemaster` with `due_date`, `fine_type`, `fine_percentage`, `fine_amount` (`controllers/admin/Transport.php:18-112`).
- **Amount**: taken live from `route_pickup_point.fees` for the student's pickup point — not stored on the student row. Changing a pickup point fee retroactively changes all dues.
- **Assignment**: when a student's route/pickup point is set (student admission/edit `controllers/Student.php:800,1706`; `admin/pickuppoint` `:129`), rows are written to `student_transport_fees` (one per selected month).
- **Collection**: same `student_fees_deposite` table with `student_transport_fee_id` set and master/feetype NULL; `fee_category = "transport"`.
- **Data-loss risk**: `Studenttransportfee_model::add` deletes all rows for the student with a *different* pickup point (`models/Studenttransportfee_model.php:22-24`) and `update` deletes months not re-selected (`:66-74`). Existing deposits keep a dangling `student_transport_fee_id`; the payment vanishes from reports and the student ledger.
- Module-gated: transport sections appear only when module `transport` is active (`controllers/Studentfee.php:142,397`).

**Hostel fees are not integrated.** `hostel_rooms.cost_per_bed` is informational only; there is no hostel entry in `Studentfeemaster_model`. Schools must model hostel charges as an ordinary fee type/group.

---

## 6. Fees Carry Forward (previous-session balance)

URL `admin/feesforward` (`controllers/admin/Feesforward.php`), RBAC `fees_carry_forward:can_view`.

1. Pick class/section → `findPreviousBalanceFees()` (`:109-182`) lists students of the **previous session** (`Session_model::getPreSession`) with their current `student_session_id`.
2. If a balance record already exists for them (`getBalanceMasterRecord`, `Studentfeemaster_model.php:212-219`), it shows the stored amount (update mode). Otherwise it computes `balance = Σ fee amount − (Σ paid + Σ discount)` over previous-session **fee groups only** (`:146-172`).
   - **Excluded**: fines (neither due nor paid), transport fees, and anything whose `student_fees_master` row was deleted.
3. User can edit each amount and a due date (default: today + `sch_settings.fee_due_days`, `:46-56`). Submit → `Studentfeemaster_model::addPreviousBal()` (`:108-183`) in a transaction:
   - get-or-create system `fee_groups` "**Balance Master**" and `feetype` "**Previous Session Balance**" (names from `config/ci-blog.php:7-8`, `is_system=1`);
   - create/update one `fee_groups_feetype` line for the current session with that due date (amount column unused);
   - upsert `student_fees_master` with `is_system=1`, `amount = balance` per student.
4. Collection then works like any fee line; for `is_system` rows the due amount is `student_fees_master.amount` instead of `fee_groups_feetype.amount` (`Studentfeemaster_model.php:294-297`, `controllers/Studentfee.php:961-963`).

Notes: a negative balance (over-payment) is carried as a negative due — there is no credit/advance concept. `getBalanceMasterRecord` builds SQL with string interpolation of the group name (`:214`).

---

## 7. Offline bank payments (student-submitted, admin-approved)

Student/parent side — `controllers/user/Offlinepayment.php`:
- `index()` (`:36-76`) — student uploads proof: `payment_date`, `bank_from`, `bank_account_transferred`, `reference`, `amount`, attachment (validated against `filetypes` settings, `:87-125`) → `offline_fees_payments` with `is_active=0`. The target fee line is taken from the **session** key `params` set earlier by the fee page.
- `getpayment()` / `download($id)` (`:212-226`) load any record by id — **no ownership check (IDOR)**: a logged-in student can read another student's payment proof by id.

Admin side — `controllers/admin/Offlinepayment.php`:
- List (`index`, `getlist`), view (`getpayment`, shows computed balance), `download`.
- `update()` (`:152-187`): `payment_status` 1 = approve, 2 = reject; admin can edit `amount` and `fine`.
- `OfflinePayment_model::update` (`models/OfflinePayment_model.php:108-165`): on approve, inside a transaction, calls `fee_deposit()` with `payment_mode='bank_payment'`, `description='Amount credited through offline bank payment Request ID : {id}'`, and stores `invoice_id = "{deposit_id}/{inv_no}"`.
- **No idempotency guard**: approving an already-approved request again posts a second deposit. No RBAC on `update`. No notification is sent to the parent on approve/reject. No balance check is done against the fee line.

---

## 8. Fee reminders (cron)

Settings: `admin/feereminder/setting` edits the 4 seeded rows of `fees_reminder` (2× "before", 2× "after", `day` offset, `is_active`) — `controllers/admin/Feereminder.php:15-54`.

Job: `Cron::feereminder($key)` (`controllers/Cron.php:101-271`), invoked by `GET /cron/{cron_secret_key}` (`index`, runs backup + fee reminder + event reminder + scheduled SMS/e-mail) or directly `GET /cron/feereminder/{key}`. Key = `sch_settings.cron_secret_key` (`:18-19`). Typically scheduled once a day on the server.

Logic per active reminder row:
- `before N` → fee lines with `due_date = today + N`; `after N` → `due_date = today − N` (`Feegrouptype_model::getFeeTypeDueDateReminder`, `models/Feegrouptype_model.php:196`).
- For each line, all assigned **active** students (`getFeeTypeStudents`, `:204`); `due_amount = line amount − Σ(amount + discount)` from the JSON. Students with `due_amount ≤ 0` are dropped (`Cron.php:250-256`).
- Sends `mailsmsconf->mailsms('fees_reminder', $student)` (template seeded at `database.sql:2167`, placeholders `{{fee_type}} {{fee_code}} {{due_date}} {{student_name}} {{school_name}} {{fee_amount}} {{due_amount}} {{deposit_amount}}`).

Bugs:
- **Transport reminders use a hard-coded date** `$dt="2022-09-09"` (`controllers/Cron.php:153` and `:222`) instead of the computed reminder date, and compute `due_amount` from `$reminder_value->amount`, a column not selected by `getTransportFeesByDueDate` (which returns `fees`). Net effect: transport reminders are effectively never sent **(high confidence)**.
- Fines are not included in the reminder due amount.
- Carry-forward (`is_system`) lines use `fee_groups_feetype.amount` (not the per-student `student_fees_master.amount`) so balance reminders are wrong **(inferred)**.
- No de-duplication/log: running the cron twice a day sends twice.

---

## 9. Legacy / dead code worth knowing

| Code | Problem |
|---|---|
| `controllers/Feecategory.php`, `controllers/Feemaster.php`, `controllers/Feetype.php` (root) | Operate on `feecategory`/`feemasters`; no RBAC; `feecategory` table not in schema; `views/feemaster/*` missing → pages error. Recommend blocking via routes. |
| `Studentfee::create/edit/delete/view/reportbyclass` | Legacy `student_fees` table. `Studentfee::delete($id)` (`:464`) calls `remove($id)` with one arg → `ArgumentCountError`. |
| `controllers/user/Studentfee.php` (student portal!) | `deleteFee`, `delete`, `deleteTransportFee`, `add_Ajaxfee`, `add_AjaxTransportfee` exist with no ownership checks. Most crash (wrong arity / `Studenttransportfee_model::remove` does not exist), but `add_Ajaxfee` (`:251-283`) **inserts rows into legacy `student_fees` from the student portal** and calls `smsgateway->StudentAddFeesMSG`. Should be removed/blocked. |
| `fee_receipt_no`, `Admin_model::addReceipt` | Unused. |

---

## 10. Notifications summary (fees)

| Event key (`notification_setting.type`) | Triggered by |
|---|---|
| `fee_submission` | Counter collection (`Studentfee::addstudentfee`, `addfeegrp`), successful online payment (doc 32) |
| `fee_processing` | Online payment recorded as pending/processing (doc 32) |
| `fees_reminder` | `Cron::feereminder` |
| `online_admission_fees_submission` / `_processing` | Online admission payments (doc 32) |

Channel selection (e-mail / SMS / mobile app, student / guardian) is controlled in *System Settings → Notification Setting*; dispatch in `libraries/Mailsmsconf.php:84-171`.

---

## 11. Consultant checklist / recommendations

1. Add RBAC checks to `Studentfee::addstudentfee`, `addfeegrp`, `addfeegroup`, `deleteStudentDiscount`, print endpoints, `admin/Feemaster::save_data/edit_data/deletegrp/remove_row`, `admin/Feediscount::delete`, `admin/Offlinepayment::update`.
2. Recompute discount and group-collection amounts server-side; fix `check_deposit` to use `amount + discount`.
3. Block un-assigning fee groups / transport months that have deposits.
4. Guard offline-payment approval against re-approval; add ownership checks in `user/Offlinepayment::getpayment/download`.
5. Fix hard-coded transport reminder date.
6. Wrap `fee_deposit*` read-modify-write in `SELECT … FOR UPDATE` inside the transaction.
7. Remove legacy controllers (`Feecategory`, root `Feemaster`/`Feetype`, `user/Studentfee` mutating methods).
