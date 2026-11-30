# 31 — Income, Expense, Payroll and Currency

> Paths are relative to `application/`. `sql:NNNN` means a line in `controllers/install/database.sql`. Anything not traced end to end is marked **(unverified)**.
> Related docs: [30-module-fees.md](30-module-fees.md), [33-finance-reports.md](33-finance-reports.md).

RBAC: `Rbac::hasPrivilege($key, $perm)` returns true for the "Super Admin" role. For every other role it looks the permission up in `roles_permissions` (`libraries/Rbac.php:22-47`). Which of view/add/edit/delete can be granted for a key is set in `permission_category` (columns `enable_view, enable_add, enable_edit, enable_delete`).

---

## 1. Income and Expense

### 1.1 Tables

| Table | Key columns | Notes |
|---|---|---|
| `income` (sql:1737) | `income_head_id`, `name` varchar(50), `invoice_no`, `date`, `amount` float(10,2), `note`, `documents`, `is_active`, `is_deleted` | FK `income_head_id → income_head.id` **ON DELETE CASCADE** (sql:8182) |
| `income_head` (sql:1758) | `income_category`, `description`, `is_active`, `is_deleted` | |
| `expenses` (sql:1101) | `exp_head_id`, `name`, `invoice_no`, `date`, `amount` float(10,2), `documents`, `note`, `is_active`, `is_deleted` | FK `exp_head_id → expense_head.id` **ON DELETE CASCADE** (sql:8081) |
| `expense_head` (sql:1122) | `exp_category`, `description`, `is_active`, `is_deleted` | |

- None of these tables has a `session_id` column, so income and expense are **not tied to an academic session**. Every search is by date only.
- `is_active` and `is_deleted` exist, but no model reads or writes them. **Every delete is a hard delete** (`Income_model.php:114-138`, `Incomehead_model.php:41-64`, `Expense_model.php:83-107`, `Expensehead_model.php:45-66`). Each insert, update and delete writes a line to the audit log through `MY_Model::log()`.
- Amounts are divided by the user's session currency rate before saving (`convertCurrencyFormatToBaseAmount`), so stored values are in **base currency** (see §3).
- Attachments are saved to `./uploads/school_income/` and `./uploads/school_expense/` by `Media_storage::fileupload`.

### 1.2 RBAC keys

| Key | sql line | view | add | edit | delete |
|---|---|---|---|---|---|
| `income` | 2550 | ✓ | ✓ | ✓ | ✓ |
| `income_head` | 2551 | ✓ | ✓ | ✓ | ✓ |
| `search_income` | 2552 | ✓ | – | – | – |
| `expense` | 2553 | ✓ | ✓ | ✓ | ✓ |
| `expense_head` | 2554 | ✓ | ✓ | ✓ | ✓ |
| `search_expense` | 2555 | ✓ | – | – | – |

### 1.3 Endpoints

**Income** (`controllers/admin/Income.php` → `Income_model` → `income`):

| URL | Lines | RBAC | Notes |
|---|---|---|---|
| `admin/income` (list and add) | 19-58 | `income:can_view` **only** | Adding a record is **not checked against `can_add`**. Only the view hides the form (`views/admin/income/incomeList.php:18`). Rules: `inc_head_id`, `name`, `date` and `amount` are required, but **there is no `numeric` rule on the amount**. The attachment is checked by `callback_handle_upload`. |
| `admin/income/edit/{id}` | 173-224 | `income:can_edit` | A new upload deletes the old file. |
| `admin/income/delete/{id}` | 100-113 | `income:can_delete` | Hard delete plus file delete. |
| `admin/income/download/{id}` | 60-64 | **none** | |
| `admin/income/incomesearch` | 226-238 | `search_income:can_view` | |
| `admin/income/getincomelist`, `checkvalidation`, `getincomesearchlist` | 240-397 | **none** | DataTables AJAX. Search mode `all` is silently changed to `this_year` (`:341-342`). Totals cover only the current page. |
| `admin/income/create`, `getByFeecategory`, `getStudentCategoryFee` | 79-131 | none | Legacy and broken. They use columns that don't exist (`Income_model::getTypeByFeecategory`, `:196-207`). |

**Expense** (`controllers/admin/Expense.php` → `Expense_model` → `expenses`): same structure. `index` (`:19-61`) checks only `expense:can_view` before adding, and the amount has a `numeric` rule (`:30`). Edit is at `:175-226`, delete at `:139-152`, and search at `expenseSearch` (`:228`), which checks `search_expense`. The DataTables endpoints `getexpenselist`, `search` and `getsearchexpenselist` (`:243-399`) and `download` (`:63`) have no RBAC check.

**Heads**: `admin/incomehead` (`controllers/admin/Incomehead.php`) is checked correctly against `income_head:*`. In `admin/expensehead` (`controllers/admin/Expensehead.php`), **`edit` checks the wrong key, `expense:can_edit`, instead of `expense_head`** (`:114`).

### 1.4 Business rules and risks

1. **Deleting a head wipes its transactions.** No usage check runs before a head is deleted. The FK cascade (sql:8081, 8182) then hard-deletes every income or expense record under that head, and their attachments are left orphaned on disk.
2. **Upload validation** (`Income.php:133-171`, `Expense.php:69-103`) reads the allowed extensions, MIME types and maximum size from `filetypes`. It trusts the MIME type sent by the browser (`$_FILES[...]['type']`), which is easy to fake.
3. **No link to other modules.** Fee collections, payroll payments and inventory purchases do **not** create income or expense rows. The income and expense ledgers only contain what staff type in by hand. A "real" profit and loss therefore needs the combined reports in doc 33.
4. **Misnamed functions.** `Income_model::getTotalExpenseBydate/Bwdate` (`:209-221`) actually return income totals.
5. **No approval workflow and no GL codes.** There is no double entry, cost centre or tax field.

---

## 2. Payroll

### 2.1 Configuration and tables

- `config/payroll.php`:
  - Staff attendance type ids (`:3-10`): present=1, late=2, absent=3, half_day=4, holiday=5, half_day_second_shift=6.
  - `payroll_status` (`:31-36`): `generated`, `paid`, `unpaid`, `not_generate`.
  - `payment_mode` (`:37-41`): `cash`, `cheque`, `online` ("transfer to bank account").
- `staff.basic_salary` is **INT** (sql:4171), so decimals are dropped. It is saved **raw, without currency conversion** (`controllers/admin/Staff.php:551,1147`). Other salary fields on `staff`: `payscale`, `epf_no`, `contract_type`, bank account, `currency_id`.
- `staff_payslip` (sql:4371-4389) has these columns:
  - `staff_id`, `basic`, `total_allowance`, `total_deduction` (float)
  - `leave_deduction` INT
  - **`tax` varchar(200)**
  - `net_salary`, `status`
  - `month`, an English month name such as `January`
  - `year`, `payment_mode`, `payment_date`, `remark`, `generated_by`

  The FK to staff is **ON DELETE CASCADE** (sql:8424). There is **no unique key on (staff_id, month, year)**; the application checks for duplicates in code (`Payroll_model::checkPayslip`, `:112-123`).
- `payslip_allowance` (sql:2511) stores `payslip_id`, `allowance_type` (free text), `amount`, `staff_id` and `cal_type`. `cal_type` is `positive` for earnings and `negative` for deductions. It cascades from both staff and payslip (sql:8301-8302).
- There are **no master tables for earning or deduction types**. They are typed in per payslip.
- `staff_payroll` (sql:4355) is unused.

### 2.2 Flow and URLs (`controllers/admin/Payroll.php`)

| Step | URL | Lines | RBAC | What happens |
|---|---|---|---|---|
| List staff for a month | `admin/payroll` (POST month/year/role) | 24-71 | `staff_payroll:can_view` | `Payroll_model::searchEmployee` LEFT JOINs staff to payslips and returns `payslip_id` (0 = none) and `status`. Active staff only. |
| Generate form | `admin/payroll/create/{month}/{year}/{staff_id}` | 73-113 | **none** | Shows the staff record, allotted leave, attendance counts for 3 months (`monthAttendance`, `:327-346`) and approved leave (`monthLeaves`, `:348-367`). These are **for information only; nothing is deducted automatically.** |
| Save payslip | `admin/payroll/payslip` (POST) | 369-497 | `staff_payroll:can_add` | Converts every amount to base currency. The only rule is that `net_salary` is required. **`leave_deduction` is always stored as `'0'`** (`:429`). Status is `generated` and `payment_date` is set to today. `createPayslip` and then `add_allowance` run per row, **not in a single transaction**. `generated_by` is not set. |
| Edit | `admin/payroll/edit/{id}`, `admin/payroll/editpayroll` | 115-325 | **none** | Syncs allowance rows (`Payroll_model::update_allowance`, `:43-67`), forces the status back to `generated`, and stores `leave_deduction` as `'0'` (`:216`). |
| Pay | `admin/payroll/paymentSuccess` (POST) | 539-562 | **none** | Sets `status='paid'`, `payment_mode`, `payment_date` and `remark` (`Payroll_model::paymentSuccess`, `:199-221`). It does not check that the payslip exists or what its current status is. |
| Set any status | `admin/payroll/paymentStatus/{status}?id=` | 532-537 | **none** | A GET request writes an **arbitrary** status string to any payslip (`Payroll_model::updatePaymentStatus`, `:180-184`). No caller found. This is a CSRF-style risk. |
| Payment modal data | `admin/payroll/paymentRecord` | 518-530 | none | JSON. |
| View or print payslip | `admin/payroll/payslipView` (POST) | 564-586 | **none** | `views/admin/payroll/payslipview.php` works out gross at display time. The header comes from `print_headerfooter` type `staff_payslip`. |
| PDF | `admin/payroll/payslippdf` | 588-603 | none | Broken: the id is hard-coded (`$id = 15`) and the view doesn't exist. |
| Revert paid → generated | `admin/payroll/revertpayroll/...` | 651-661 | `staff_payroll:can_delete` | Keeps the old payment fields. |
| Delete payslip | `admin/payroll/deletepayroll/...` | 639-649 | `staff_payroll:can_delete` | Hard delete. |
| Payroll report | `admin/payroll/payrollreport` | 605-637 | `payroll_report:can_view` | `getpayrollReport` returns **paid only**. |

Anyone logged in to the staff panel can reach every endpoint marked **none**.

`permission_category` gives `staff_payroll` edit=0 (sql:2614). The Edit button in `views/admin/payroll/stafflist.php:184` requires `can_edit`, so **only Super Admin ever sees Edit**. The edit endpoints themselves are unguarded.

### 2.3 Salary calculation

- Everything is calculated **in browser JavaScript** (`views/admin/payroll/create.php:232-277`, and the same code in `edit.php`):
  - `gross = basic + Σ earnings − Σ deductions`
  - `net = gross − tax`
- Tax is a flat amount typed in by the user. The edit form calls it `tax_percent`, but it is still an amount (`edit.php:248`). There is no percentage, slab, PF/ESI or statutory logic.
- **The server never recalculates or cross-checks the totals.** It saves the `total_allowance`, `total_deduction` and `net_salary` values exactly as posted (`Payroll.php:375-430`). Gross is not stored.
- **Currency bug (medium confidence):** `create.php:169-175` pre-fills `basic` from the raw `staff.basic_salary`, but the save handler divides it by the user's currency rate. A staff user working in a non-base currency will store a wrong basic salary.
- Other view quirks in `stafflist.php:168-208`:
  - The revert and delete links pass `date("Y")` instead of the selected year.
  - The delete link is labelled and confirmed as "revert".

### 2.4 Integrations

- **Paying a payslip creates no expense row.** Payroll reaches finance reports only through `Payroll_model::getbetweenpayrollReport` (`:297-321`), which filters on `payment_date` **with no status filter**. Generated-but-unpaid payslips (whose `payment_date` is the generation date) therefore show up as payroll outflow in `financereports/payroll` (doc 33).
- **No notifications.** `mailsmsconf` is loaded (`:10-12`) but never called, so staff get no e-mail or SMS on generate or pay.
- Staff profile salary totals use `getSalaryDetails` (paid only, `Payroll_model:243-247`).
- Payslips are keyed by month name and year only, with no academic session.

---

## 3. Currency (multi-currency)

### 3.1 Storage

- `currencies` (sql:498-507) has `name`, `short_name`, `symbol`, **`base_price` varchar(10)** (the rate against base) and `is_active`.
- The school's base currency is `sch_settings.currency` (a currencies id). `Setting_model::get()` joins it (`models/Setting_model.php:25-30`).
- Each user can pick their own currency: `staff.currency_id` (sql:4143) or `users.currency_id` (sql:5210) for students and parents. `0` means "use the school's currency".
- At login, `Site.php:131-134` (staff) and `:537-541` (students and parents) copy `currency`, `currency_base_price`, `currency_symbol` and `currency_format` into the session. Guests and the front site use `Customlib:560-599`.

### 3.2 Conversion helpers (`helpers/custom_helper.php`)

| Helper | Lines | Formula | Used for |
|---|---|---|---|
| `amountFormat($amt)` | 400-423 | amt × session rate, then formatted (includes Indian grouping) | display |
| `convertBaseAmountCurrencyFormat($amt)` | 425-431 | amt × rate, 2 decimals | pre-filling forms and sending amounts to gateways |
| `convertCurrencyFormatToBaseAmount($amt)` | 434-440 | amt ÷ rate | saving |

The **database stores base currency**. Income, Expense, Payroll, Fee master, fee collection, discounts, transport, offline payments and others all divide by the rate when saving.

Caveats:
1. **The base currency's rate must be 1.** Changing the school currency (`admin/currency/changeactive`) does not rescale stored amounts and does not reset the new base's rate. If that rate is not 1, every displayed amount is multiplied by it.
2. **Rates are cached in the session.** A rate change doesn't reach logged-in users until they log in again or switch currency.
3. **Some values are never converted:** `staff.basic_salary` (§2.3), cumulative fine slabs (doc 30 §2.1), and group-collection hidden fields (doc 30 §4.3).

### 3.3 Admin (`controllers/admin/Currency.php`)

- `index` (`:15-34`) checks `currency:can_view` (sql:2758).
- **None of the write endpoints check RBAC:**
  - `editprice` (`:36-46`) can set any rate, including 0.
  - `editsymbol` (`:48-58`)
  - `changestatus` (`:60-70`)
  - `changeactive` (`:73-84`) changes the school's base currency.
  - `change_currency` (`:86-98`) is the user's own switcher. It doesn't check that the chosen currency is active.
- `Currency_model` (`:21-53`) does plain updates with no validation.
- The UI disables the rate field for the base currency (`views/admin/currency/index.php:51-57`), but the server doesn't enforce this.

### 3.4 Gateways and currency

Most gateways convert the base total with `convertBaseAmountCurrencyFormat()` and send the **student's session currency** (`params['invoice']->currency_name`, set at `controllers/user/User.php:770`). The deposit is recorded in **base** amounts from the payment session (doc 32). **PayPal is the exception** (medium confidence): it sends the base amount with the school currency code (`controllers/user/gateway/Paypal.php:16,60-73`).

---

## 4. Summary of risks

1. RBAC is missing on:
   - payroll `create`, `edit`, `editpayroll`, `paymentSuccess`, `paymentStatus`, `payslipView`
   - adding income or expense (only view is checked)
   - income/expense AJAX and download endpoints
   - all currency write endpoints
2. Wrong keys: `Expensehead::edit` checks `expense`. `staff_payroll` edit can't be granted to any role other than Super Admin.
3. Deleting a head cascades to a hard delete of its records. `is_deleted` is never used.
4. Payroll totals come only from the browser. Leave deduction is always 0, and payslip plus allowances are not saved atomically.
5. Paying payroll doesn't post an expense, and the payroll finance report includes unpaid payslips.
6. Income, expense and payroll are not session-scoped. The "this year" filters use the calendar year.
