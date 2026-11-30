# 33 — Finance Reports

> Paths are relative to `application/`. `sql:NNNN` means a line in `controllers/install/database.sql`. For the underlying data model, see [30](30-module-fees.md) (fees ledger JSON), [31](31-module-income-expense-payroll.md) (income, expense, payroll, currency) and [32](32-payment-gateways.md) (online payments).

---

## 1. Where the reports live

| Area | Controller | Menu |
|---|---|---|
| Finance report hub | `controllers/Financereports.php` (URL `financereports/<method>`) | *Reports → Finance* (`views/financereports/_finance.php`) |
| Transaction search (orphaned) | `controllers/admin/Transaction.php` | not linked anywhere |
| Older PDF and report entry points | `controllers/Report.php` | *Reports* landing pages |
| Payroll report (HR menu) | `admin/payroll/payrollreport` (doc 31) | *Human Resource* |

**RBAC is enforced only in the menu for many reports.** `views/financereports/_finance.php:9-63` shows each link only if the user has the right permission key. Many controller methods don't repeat that check, so **typing the URL directly bypasses it** (see the table in §3).

---

## 2. Common filters and calculation mechanics

### 2.1 Date-range filter

`Customlib::get_betweendate($search_type)` (`libraries/Customlib.php:1576-1666`) gets its dropdown values from `get_searchtype()` (`:1669-1687`). The options are:

- `today`, `this_week`, `last_week`
- `this_month`, `last_month`, `last_3_month`, `last_6_month`, `last_12_month`
- `this_year`, `last_year`
- `period`, which reads `date_from` and `date_to` from `$_POST`
- `all time`

`this_year` and `last_year` are **calendar years** (1 January to 31 December), not the academic session. Most reports default to `this_year` when no search type is posted.

### 2.2 How fee amounts are calculated

All fee payments are stored as JSON inside `student_fees_deposite.amount_detail` (doc 30 §1.2). Fee reports therefore work like this:

1. Load every deposit row for the **current session** (`student_session.session_id = current_session`, for example `Studentfeemaster_model.php:705-706`).
2. `json_decode` each row. Then loop **one day at a time** from the start date to the end date and keep the entries whose `date` matches (`findObjectById`, `findObjectByCollectId`, `findOnlineObjectById`; `models/Studentfeemaster_model.php:900-950, 1146-1160`).

Consequences:

- **Performance.** A large date range multiplied by many students is O(days × payments) in PHP.
- **Current session only.** Money received this year against *last* session's fees does not appear once the current session is switched. Carry-forward balances do appear, as the "Balance Master" group.
- **Entry date only.** A payment is filtered by its `date` field, which is the date typed in at the counter, not when the record was created. Back-dated receipts land in past periods.
- **Orphaned payments disappear.** Deposits whose fee assignment or transport month was deleted drop out of every report (doc 30 §3, §5).
- **Currency.** Amounts are stored in base currency and displayed with `amountFormat()`, which converts them to the viewer's session currency.

### 2.3 Totals

The DataTables-based reports (income, expense, group reports) add up their totals in PHP **for the current page only**, not for the whole filtered result. The group reports show row amounts without a currency symbol but subtotals with one (`Financereports.php:1073`).

---

## 3. Report catalogue (`controllers/Financereports.php`)

| Report (menu label) | URL / method | Lines | Permission checked in the controller | Menu key | Filters | Data source → tables |
|---|---|---|---|---|---|---|
| Finance landing page | `finance` | 22-30 | **none** | – | – | – |
| **Balance Fees Statement** | `reportduefees` | 32-119 | `balance_fees_statement` | same | class, section; "due as of today" | `Studentfeemaster_model::getStudentDueFeeTypesByDate` (`:1331`), `studentDepositByFeeGroupFeeTypeArray` (`:1360`), `getStudentTransportFees` (`:1349`, only if the transport module is on) → `fee_groups_feetype`, `student_fees_master`, `student_fees_deposite`, `student_transport_fees`, `transport_feemaster`, `route_pickup_point` |
| Print of the above | `printreportduefees` | 121-192 | **none** | – | – | same |
| **Daily Collection Report** | `reportdailycollection` | 194-251 | `daily_collection_report` | same | `date_from`, `date_to` (required) | `getCurrentSessionStudentFees` (`:1261`), aggregated per day in PHP (`:216-244`) |
| Drill-down for daily collection | `feeCollectionStudentDeposit` (AJAX) | 253-265 | **none** | – | deposit IDs | `getFeesDepositeByIdArray` (`:1295`) |
| **Fees Statement** (per student) | `reportbyname` | 267-324 | `fees_statement` | same | class, section, student | `getStudentFeesByClassSectionStudent` (`:221`) plus transport fees |
| **Balance Fees Report** | `studentacademicreport` | 326-440 | `balance_fees_report` | same | type (`all`, `balance`, `paid`; `Customlib::getPaymenttype`, `:85-92`), class, section | `Student_model::searchByClassSectionWithSession` / `getStudents`, `Studentfeemaster_model::getTransStudentFees` (`:304`) |
| **Fees Collection Report** | `collection_report` | 442-538 | **`collect_fees`** (wrong key) | `fees_collection_report` (sql:2664) | search type, collected by, fee type (including the pseudo type `transport_fees`), group by class, collector or payment mode, class, section | `Studentfeemaster_model::getFeeCollectionReport` (`:691-814`); collectors from `get_feesreceived_by` (`:672`) |
| **Online Fees Collection Report** | `onlinefees_report` | 540-571 | **none** | `online_fees_collection_report` | search type | `getOnlineFeeCollectionReport` (`:1164+`) |
| **Balance Fees Report With Remark** | `duefeesremark` | 573-668 | `balance_fees_report_with_remark` | same | class and section (required) | `Studentfee_model::getDueStudentFeesByDateClassSection` (`models/Studentfee_model.php:219-280`) |
| Print of the above | `printduefeesremark` | 714-796 | `fees_statement` (wrong key) | – | – | same |
| **Income Report** | `income`, then `getincomelistbydt` (DataTables) | 798-807, 836-889 | **none** | `income_report` (sql:2666) | search type (validated by `searchreportvalidation`, `:809-834`) | `Income_model::search('', from, to)` → `income`, `income_head` |
| **Expense Report** | `expense`, then `getexpenselistbydt` | 891-917, 919-970 | **none** | `expense_report` | search type | `Expense_model::search` → `expenses`, `expense_head` |
| **Payroll Report** | `payroll` | 972-1002 | **none** | `payroll_report` | search type | `Payroll_model::getbetweenpayrollReport` (`:297-321`) → `staff_payslip`, `staff`, `roles`, `department`, `staff_designation` |
| **Income Group Report** | `incomegroup`, `dtincomegroupreport`, `getgroupreportparam` | 1004-1127 | **none** | `income_group_report` | search type, income head | `Income_model::searchincomegroup` (`:49-64`) |
| **Expense Group Report** | `expensegroup`, `dtexpensegroupreport` | 1129-1242 | **none** | `expense_group_report` | search type, expense head | `Expensehead_model::searchexpensegroup` (`:120-135`) |
| **Online Admission Fees Collection** | `onlineadmission` | 1244-1282 | `online_admission` (a settings key, not a report key) | `online_admission` | search type | `Onlinestudent_model::getOnlineAdmissionFeeCollectionReport` (`:550+`) → `online_admissions` joined to `online_admission_payment` |
| **Income vs Expense balance** | `incomeexpensebalancereport` | 1284-1315 | **none**, and the menu link itself is not gated (`_finance.php:63`) | – | search type | `Income_model::incomeexpensebalancereport` (`:223-233`): a `UNION` of `expenses.*` and `income.*` |

### 3.1 How each report behaves

- **Fees Collection Report** (`getFeeCollectionReport`):
  - Unions regular fee lines with transport fees, which appear as the pseudo fee type "Transport Fees" (`Studentfeemaster_model.php:719-747`).
  - Filters by `received_by` (the staff ID stored in the JSON) and by payment mode.
  - Online payments have `received_by = ''`, so they never appear under a collector filter.
  - Carry-forward lines are labelled with the system names "Balance Master" and "Previous Session Balance".
- **Online Fees Collection Report** counts a payment as "online" if its `payment_mode` is **not** one of `Cash`, `Cheque`, `DD` (`findOnlineObjectById`, `Studentfeemaster_model.php:1148-1156`).
  - The counter screen also offers `bank_transfer`, `upi` and `card` (`views/studentfee/_getBalanceFee.php:151-157`). Approved offline bank payments use `bank_payment`.
  - **So the "Online" report includes counter collections made by bank transfer, UPI or card, and approved bank-slip payments.** Finance teams should reconcile it against gateway settlement reports with that in mind.
- **Daily Collection** loops over every current-session deposit for each day in the range (`:216-244`). Discounts and fines are shown separately.
- **Balance Fees reports** work out fines on the fly (doc 30 §2.2). The *Balance Fees Statement* shows lines due as of today. *Balance Fees Report* can show all, balance-only or paid-only students.
- **Payroll finance report** filters `staff_payslip.payment_date` with **no status filter**. At generation time `payment_date` is set to that day (doc 31 §2.2), so **generated-but-unpaid payslips count as payroll outflow**. The HR report `admin/payroll/payrollreport` includes paid payslips only, so the two reports can disagree.
- **Income vs Expense balance**:
  - The `UNION` relies on column position, and `expenses` and `income` have different column orders, so one unaliased column (documents or note) is mismatched. The explicitly aliased `note` and `category` columns are correct.
  - **It does not include fee collections or payroll**, so it is not a school profit-and-loss statement.
- **Income, expense and payroll reports are not session-scoped** (their tables have no `session_id`). Fee reports **are** session-scoped. A "this year" view across all modules therefore mixes calendar-year income and expense with current-session fees.
- **Hostel income** has no report of its own, because hostel fees are not a separate ledger (doc 30 §5).

### 3.2 Security issues in reports

- **Missing permission checks** on `onlinefees_report`, `income`, `expense`, `payroll`, `incomegroup`, `expensegroup`, `incomeexpensebalancereport`, `printreportduefees`, `feeCollectionStudentDeposit` and the DataTables endpoints. Any logged-in staff member can read payroll and financial data by typing the URL.
- **Wrong permission keys:**
  - `collection_report` checks `collect_fees` instead of `fees_collection_report`.
  - `printduefeesremark` checks `fees_statement`.
  - `onlineadmission` checks the settings key `online_admission`.
- **SQL injection:** `Studentfee_model::getDueStudentFeesByDateClassSection` builds raw SQL from the POSTed `class_id` and `section_id` (`models/Studentfee_model.php:219-226`), which are only validated as `required|xss_clean`. The same pattern appears in `getStudentFees` and `getPreviousStudentFees` (`Studentfeemaster_model.php:285, 1071`).

---

## 4. `controllers/admin/Transaction.php`

- `admin/transaction/searchtransaction` (`:16-59`) has **no RBAC check**.
- For a date range it combines:
  - `Expense_model::search`
  - `Payroll_model::getbetweenpayrollReport`
  - `Income_model::search`
  - `Studentfeemaster_model::getFeeBetweenDate` (`:815`)
- It passes DataTables JSON to `views/admin/transaction/searchtransaction`.
- **No menu item or link points to it.** It looks like a legacy combined cash-book screen. It is the closest thing to an all-sources transaction list, but it shares the payroll status problem above.

---

## 5. `controllers/Report.php` (finance-related parts)

| Method | Lines | RBAC | What it does |
|---|---|---|---|
| `pdfStudentFeeRecord` | 21-46 | none | `Studentfee_model::getDueFeeBystudent` (legacy) |
| `pdfByInvoiceNo` | 48-61 | none | `getFeeByInvoice` |
| `pdfDepositeFeeByStudent/{id}` | 63-98 | none | `getStudentFees` |
| `transactionSearch` | 249-268 | none | GET `datefrom` and `dateto`; expenses plus fees; mPDF download |
| `feescollectionreport`, `finance` | 469-477, 813-821 | menu | landing pages |
| `gerenalincomereport` | 479-502 | – | mislabelled: actually runs `book_model->bookinventory` |
| `human_resource` | 514-522 | menu | links to `admin/payroll/payrollreport` |

---

## 6. Reconciliation tips for finance consultants

1. **Fee cash book.** Use *Fees Collection Report* grouped by payment mode for the period. Remember that it covers **only the current session's fee assignments**; switch the session to see prior-session receipts.
2. **Gateway reconciliation.** Compare *Online Fees Collection* against gateway settlements, excluding `bank_transfer`, `upi`, `card` and `bank_payment`. The gateway transaction ID appears only in the payment's description text. Because several gateways can be forged or replayed (doc 32), check any receipt with `payment_mode` = Razorpay, Instamojo, Midtrans, iPay Africa, JazzCash, Billplz, SSLCommerz, WalkingM, PayU, toyyibPay, Skrill or PayHere against the gateway dashboard.
3. **Payroll.** Use `admin/payroll/payrollreport` (paid only), not the Finance → Payroll report, which includes payslips that are generated but not paid.
4. **Income and expense.** These contain only manual entries. Fee receipts and salary payments are **not** posted into them.
5. **Deleted receipts** leave no trace in the reports. The only record is the audit log (`MY_Model::log`) entry, "Update/Delete On student fees deposite id N".
