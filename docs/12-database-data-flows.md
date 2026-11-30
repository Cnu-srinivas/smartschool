# 12 - Database data flows

This page follows the main business records through the tables. Each flow names the controller and model code that does the writes. Paths are relative to `application/`. For column details see [11-database-tables.md](11-database-tables.md). For conventions and the session concept see [10-database-overview.md](10-database-overview.md).

In the SQL examples, `:current_session` means `sch_settings.session_id`, or the session the user switched to (see overview section 4).

---

## 1. Student admission

Entry point: `controllers/Student.php::create()` (single form, around lines 540-900) and `Student.php::import()` (CSV, around lines 1200-1290).

```
students ──► custom_field_values ──► student_session ──► student_fees_master (per fee group)
                                          │           ├─► student_fees_discounts (per discount)
                                          │           └─► student_transport_fees (per month)
                                          └─ users (student login) + users (parent login) ──► students.parent_id
                                             student_doc (uploaded documents)
```

Steps, in order. There is **no single DB transaction around the whole sequence**. Each model call opens its own transaction.

1. **`students`**. `Student_model::add($data, $data_setting)` inserts the profile. If `sch_settings.adm_auto_insert` is on, the admission number was built from `adm_prefix`, `adm_start_from` and `adm_no_digit`, and `adm_update_status` is set to 1 after the first use.
2. **`custom_field_values`**. `Customfield_model::insertRecord()` writes `(belong_table_id = students.id, custom_field_id, field_value)`.
3. **`student_session`**. `Student_model::add_student_session()` writes `{student_id, class_id, section_id, session_id, fees_discount, route_pickup_point_id, vehroute_id}`. It upserts on `(session_id, student_id)`.
4. **Fees**. `Studentfeemaster_model::assign_bulk_fees($fee_session_group_ids, $student_session_id, [])` inserts one `student_fees_master` row per selected fee group, with `is_system = 0`.
5. **Discounts**. `Feediscount_model::allotdiscount()` inserts into `student_fees_discounts (student_session_id, fees_discount_id)`.
6. **Transport**. `Studenttransportfee_model::add()` inserts one `student_transport_fees` row per selected `transport_feemaster` month. Any rows for a different pickup point are deleted first.
7. **Logins** (`User_model::add`):
   - A student row in `users`: `username = <student_login_prefix><students.id>`, a random 6-character password stored **in plain text**, `user_id = students.id`, `role = 'student'`.
   - For a new family, a parent row: `username = <parent_login_prefix><students.id>`, `user_id = 0`, `role = 'parent'`, `childs = '<students.id>'`. Then `students.parent_id` is set to that `users.id`.
   - For a sibling, `students.parent_id` is copied from the sibling. The dead `add_student_sibling()` path writes to a `student_sibling` table that does not exist.
8. **Documents**. `Student_model::adddoc()` inserts into `student_doc`. Files go to `uploads/student_documents/<students.id>/`.
9. A barcode or QR image is generated for the admission number by `Customlib::generatebarcode`. Nothing is stored in the database.

```sql
-- Students enrolled in a class/section in the current session
SELECT s.id, s.admission_no, s.firstname, s.lastname, ss.id AS student_session_id
FROM student_session ss
JOIN students s ON s.id = ss.student_id
WHERE ss.session_id = :current_session
  AND ss.class_id = :class_id AND ss.section_id = :section_id
  AND s.is_active = 'yes';          -- varchar flag!
```

---

## 2. Fees: setup, assignment, collection

### 2.1 Fee setup (per session)

| Step | Table | Written by |
|---|---|---|
| Fee type master (Tuition, Admission...) | `feetype` | `Feetype_model` |
| Fee group master | `fee_groups` | `Feegroup_model` |
| Activate a group for the session. This is the "Fees Master" screen. | `fee_session_groups (fee_groups_id, session_id)` | `Feesessiongroup_model::group_exists()` creates it on demand |
| Add a fee type line to the session group | `fee_groups_feetype (fee_session_group_id, fee_groups_id, feetype_id, session_id, amount, due_date, fine_type, fine_percentage, fine_amount, fine_per_day)` | `Feesessiongroup_model::add()` |
| Slab fines, when `fine_type = 'cumulative'` | `cumulative_fine (fee_groups_feetype_id, overdue_day, fine_amount)` | `Feegrouptype_model` |
| Discounts | `fees_discounts (session_id, code, type, percentage/amount, discount_limit, expire_date)` | `Feediscount_model` |
| Transport months | `transport_feemaster (session_id, month, due_date, fine_*)` + `route_pickup_point.fees` | `Transportfee_model`, `Routepickuppoint_model` |

`fine_type` takes one of `none`, `fix`, `percentage` or `cumulative`. The fine is computed at collection time in `controllers/Studentfee.php` ~948, `controllers/user/User.php` ~1038 and `controllers/user/gateway/Payment.php` ~104. It is **not** stored until a payment records `amount_fine`.

### 2.2 Assigning fees to students

- On admission, see section 1 step 4.
- In bulk, `controllers/Studentfee.php::addfeegroup()` calls `Studentfeemaster_model::add()` for each ticked student and `::delete()` for each unticked one. `add()` does nothing if a row with the same `(student_session_id, fee_session_group_id)` already exists.

The student then owes **every `fee_groups_feetype` line** of that session group. There is no per-student fee line table. The amount comes from `fee_groups_feetype.amount`. The only exception is the balance-forward group (section 8), where `student_fees_master.amount` holds the amount.

### 2.3 Collection: `student_fees_deposite` and `amount_detail`

`student_fees_deposite` holds **one row per (student_fees_master_id, fee_groups_feetype_id)**, or one row per `student_transport_fee_id` for transport. Every payment against that line, including partial payments, is **appended to the JSON column `amount_detail`** (`text`). The row is never duplicated.

Writers:

- `Studentfeemaster_model::fee_deposit()` for a single line.
- `::fee_deposit_bulk()` for several lines. It is used by `Studentfee::addfeegrp` and by every online gateway in `controllers/user/gateway/*.php`.
- `Gateway_ins_model::fee_deposit_bulk()` for gateway webhooks.
- `OfflinePayment_model::update()` when a bank transfer is approved.

The payload is built in `controllers/Studentfee.php` ~568 (single) and ~1061 (bulk):

```php
$json_array = array(
    'amount'          => ...,   // amount paid now, in base currency
    'amount_discount' => ...,   // discount given with this payment
    'amount_fine'     => ...,   // fine collected with this payment
    'date'            => 'Y-m-d',
    'description'     => ...,   // note, e.g. "Online fees deposit through Razorpay TXN ID: ..."
    'collected_by'    => 'Admin Name(9000)',   // name(employee_id); empty for online
    'payment_mode'    => 'Cash' | 'Cheque' | 'DD' | 'bank_transfer' | 'upi' | 'card' | 'bank_payment' | '<Gateway name>',
    'received_by'     => staff.id,             // '' for online payments
    // online gateways also add:
    // 'processing_charge_type', 'gateway_processing_charge'
);
```

Merge logic (`Studentfeemaster_model.php` lines ~520-560 and ~600-640):

```php
$row = SELECT * FROM student_fees_deposite WHERE student_fees_master_id=? AND fee_groups_feetype_id=?;
if ($row) {
    $a = json_decode($row->amount_detail, true);
    $inv_no = max(array_keys($a)) + 1;       // next sub-invoice number
    $new['inv_no'] = $inv_no;
    $a[$inv_no] = $new;
    UPDATE student_fees_deposite SET amount_detail = json_encode($a) WHERE id = $row->id;
} else {
    $new['inv_no'] = 1;
    INSERT student_fees_deposite (..., amount_detail = json_encode(['1' => $new]));
}
```

Resulting JSON. Keys are sub-invoice numbers. After a deletion there can be gaps, and JSON may turn the keys into a list when they are sequential from 0, which never happens here because they start at 1.

```json
{
  "1": {"amount":"500.00","amount_discount":"0","amount_fine":"0","date":"2025-04-10",
        "description":"","collected_by":"<staff name>(<employee id>)","payment_mode":"Cash",
        "received_by":"12","inv_no":1},
  "2": {"amount":"250.00","amount_discount":"50","amount_fine":"20","date":"2025-05-15",
        "description":"","collected_by":"<staff name>(<employee id>)","payment_mode":"upi",
        "received_by":"12","inv_no":2}
}
```

- **Receipt/invoice number** = `"<student_fees_deposite.id>/<inv_no>"`. For example `offline_fees_payments.invoice_id` stores this string, and `Studentfeemaster_model::getFeeByInvoice($invoice_id, $sub_invoice_id)` reads it back.
- **Discounts applied with a payment** are written to `student_applied_discounts (student_fees_deposite_id, student_fees_discount_id, invoice_id, sub_invoice_id)`.
- **Revert or delete a payment**: `Studentfee_model::remove($id, $sub_invoice)` does `unset($a[$sub_invoice])`. It rewrites the JSON, or deletes the row when the JSON becomes empty, and also calls `StudentAppliedDiscount_model::remove()`.
- **Balance of a fee line** = `fee_groups_feetype.amount` minus the sum of `amount` minus the sum of `amount_discount` over the JSON entries. `controllers/admin/Feesforward.php` ~155-172 and the fee views use this formula. Fines are tracked separately as the sum of `amount_fine`.

Reports cannot filter on JSON in SQL. The code loads the rows and filters by `date` and `received_by` in PHP, for example `Studentfeemaster_model::getFeeCollectionReport()`, `findObjectById()` and `findObjectByCollectId()`. On MySQL 8 you can do the same ad hoc with `JSON_TABLE`:

```sql
-- All fee payments between two dates (MySQL 8+)
SELECT d.id AS invoice_id, p.inv_no, p.pay_date, p.amount, p.amount_discount, p.amount_fine, p.payment_mode,
       s.admission_no, ft.code AS fee_code, fg.name AS fee_group
FROM student_fees_deposite d
JOIN JSON_TABLE(d.amount_detail, '$.*' COLUMNS (
        inv_no INT PATH '$.inv_no',
        pay_date DATE PATH '$.date',
        amount DECIMAL(10,2) PATH '$.amount',
        amount_discount DECIMAL(10,2) PATH '$.amount_discount',
        amount_fine DECIMAL(10,2) PATH '$.amount_fine',
        payment_mode VARCHAR(50) PATH '$.payment_mode')) p
JOIN student_fees_master sfm ON sfm.id = d.student_fees_master_id
JOIN student_session ss ON ss.id = sfm.student_session_id
JOIN students s ON s.id = ss.student_id
JOIN fee_groups_feetype fgt ON fgt.id = d.fee_groups_feetype_id
JOIN feetype ft ON ft.id = fgt.feetype_id
JOIN fee_groups fg ON fg.id = fgt.fee_groups_id
WHERE p.pay_date BETWEEN '2025-04-01' AND '2025-04-30';
```

```sql
-- Outstanding fee lines for one student_session (mirrors Studentfeemaster_model::getStudentFees)
SELECT sfm.id AS student_fees_master_id, fg.name, ft.code, fgt.amount, fgt.due_date,
       IFNULL(d.amount_detail, '0') AS amount_detail   -- decode in PHP / JSON_TABLE
FROM student_fees_master sfm
JOIN fee_session_groups fsg ON fsg.id = sfm.fee_session_group_id
JOIN fee_groups_feetype fgt ON fgt.fee_session_group_id = fsg.id
JOIN fee_groups fg ON fg.id = fgt.fee_groups_id
JOIN feetype ft ON ft.id = fgt.feetype_id
LEFT JOIN student_fees_deposite d
       ON d.student_fees_master_id = sfm.id AND d.fee_groups_feetype_id = fgt.id
WHERE sfm.student_session_id = :student_session_id;
```

Transport fees follow the same pattern. `student_fees_deposite.student_transport_fee_id` is set, and `student_fees_master_id` and `fee_groups_feetype_id` are NULL. The amount due is `route_pickup_point.fees` for that month's `transport_feemaster` row. See `Studentfeemaster_model::getTransStudentFees()` and `getStudentTransportFees()`.

### 2.4 Online and offline payments

- **Gateways that confirm synchronously** (Razorpay, Stripe, Paytm, ... in `controllers/user/gateway/*.php`) call `Studentfeemaster_model::fee_deposit_bulk()` straight after success. `payment_mode` is the gateway name and `received_by` is empty.
- **Gateways that confirm asynchronously** (Payfast, Payhere, Toyyibpay, Skrill, Twocheckout...):
  1. Insert `gateway_ins` (a unique txn id, `module_type`, `parameter_details`, `payment_status`).
  2. Insert one `student_fees_processing` row per fee line, with `amount_detail` as a single JSON **object**, not keyed.
  3. The IPN handler in `controllers/gateway_ins/*.php` stores the raw callback in `gateway_ins_response`. On success it moves the lines into `student_fees_deposite` through `Gateway_ins_model::fee_deposit_bulk()`. `deleteBygateway_ins_id()` then removes the processing rows.
- **Offline bank payment** (`sch_settings.is_offline_fee_payment = 1`):
  1. The student or parent inserts `offline_fees_payments` with `is_active = 0` (pending).
  2. An admin approves it in `controllers/admin/Offlinepayment.php`, and `OfflinePayment_model::update()` runs. On approval (`is_active = 1`) it calls `fee_deposit()` with `payment_mode = 'bank_payment'` and writes `invoice_id = "<deposit id>/<inv_no>"` back to `offline_fees_payments`. `is_active = 2` means rejected.

---

## 3. Attendance recording

### Students

The mode is `sch_settings.attendence_type`: 0 = day-wise, 1 = period-wise (radio buttons in `views/setting/attendancetype.php`).

**Day-wise.** `controllers/admin/Stuattendence.php::index()` builds one row per student:

```php
['student_session_id'=>..., 'attendence_type_id'=>1..6, 'remark'=>..., 'in_time'=>..., 'out_time'=>..., 'date'=>'Y-m-d']
```

`Stuattendence_model::addorUpdate()` then upserts on `(student_session_id, date)` in `student_attendences`. No unique index backs this. `in_time`/`out_time` are cleared for Absent (4) and Holiday (5). Absent and present lists trigger SMS/email via `notification_setting` types `student_absent_attendence` and `student_present_attendence`. QR and biometric attendance write the same table with `qrcode_attendance = 1` or `biometric_attendence = 1`. Late or present status comes from `student_attendence_schedules` for the class-section (`Stuattendence_model::onlineattendence()` and `student_schedule_hours()`).

**Period-wise.** `controllers/admin/Subjectattendence.php` and `Studentsubjectattendence_model::add()/addorUpdate()` write `student_subject_attendances (student_session_id, subject_timetable_id, attendence_type_id, date)`.

**Leave.** A student applies through `student_applyleave` (status 0/1/2, `approve_by` = staff.id).

Type ids are hard-coded in `config/mailsms.php` `$config['attendence']`: present=1, late_with_excuse=2, late=3, absent=4, holiday=5, half_day=6.

```sql
-- Monthly attendance summary per student (day-wise)
SELECT ss.student_id, at.type, COUNT(*) AS days
FROM student_attendences sa
JOIN student_session ss ON ss.id = sa.student_session_id
JOIN attendence_type at ON at.id = sa.attendence_type_id
WHERE ss.session_id = :current_session AND ss.class_id = :class_id AND ss.section_id = :section_id
  AND sa.date BETWEEN '2025-06-01' AND '2025-06-30'
GROUP BY ss.student_id, at.type;
```

### Staff

`controllers/admin/Staffattendance.php` and `Staffattendancemodel` write `staff_attendance (staff_id, date, staff_attendance_type_id, in_time, out_time, remark)`. QR windows are defined per role in `staff_attendence_schedules`. Payroll reads this table (section 5).

---

## 4. Exam marks to results and marksheet

The current module is the "exam group" module. The tables `exams` and `exam_schedules`, and the missing `exam_results`, belong to the legacy design.

```
exam_groups (exam_type = grading system key)
  └─< exam_group_class_batch_exams (exam, session_id, passing_percentage, is_publish, is_rank_generated, use_exam_roll_no)
        ├─< exam_group_class_batch_exam_subjects (subject_id, date/time, room, max_marks, min_marks, credit_hours)
        ├─< exam_group_class_batch_exam_students (student_id, student_session_id, roll_no, rank, teacher_remark)
        └─< exam_group_exam_results (exam_group_class_batch_exam_student_id, exam_group_class_batch_exam_subject_id,
                                       attendence 'present'|'absent', get_marks, note)
exam_group_exam_connections (exam_group_id, exam_group_class_batch_exams_id, exam_weightage)   -- consolidated result
grades (exam_type, name, point, mark_from, mark_upto)    mark_divisions (name, percentage_from, percentage_to)
template_marksheets / template_admitcards
```

1. **Create** an exam group and its exams: `Examgroup_model::add()` and `add_exam()`.
2. **Add subjects**: `Examsubject_model` / `Batchsubject_model` write `exam_group_class_batch_exam_subjects`.
3. **Assign students**: `Examstudent_model::add_student()` inserts into `exam_group_class_batch_exam_students` when the `(exam, student_session_id)` pair is not there yet, and deletes unticked students.
4. **Enter marks**: `controllers/admin/Examgroup.php` ~508-530 builds rows. `attendence` defaults to `"present"`. `Examgroupstudent_model::add_result()` upserts on `(exam_group_class_batch_exam_subject_id, exam_group_class_batch_exam_student_id)` in `exam_group_exam_results`. CSV import follows the same path (`Examgroup.php` ~60). The nullable FK column `exam_group_student_id` is not filled by this path.
5. **Rank**: `Examresult_model::updaterank()` batch-updates `exam_group_class_batch_exam_students.rank` and sets `exam_group_class_batch_exams.is_rank_generated = 1`.
6. **Publish**: `exam_group_class_batch_exams.is_publish = 1` makes results visible in the student panel. `sch_settings.exam_result` controls whether the public result page is available.
7. **Result and marksheet**: `controllers/admin/Examresult.php::printmarksheet()` loads `template_marksheets` and `Examresult_model::getExamResults($exam_id, $exam_group_id, $students)`:
   - When the exam is the **last** entry in `exam_group_exam_connections`, the consolidated result is built. The marks of each connected exam are weighted: `get_marks * exam_weightage / 100` (`getConsolidateRatio()` in the views).
   - Otherwise only that exam's subjects and marks are returned (`getStudentResultByExam()`).
   - Grade, point and division are computed **in the view layer** (`views/admin/examresult/_printmarksheet.php`, `_getExam.php`, `views/student/studentShow.php` ~3593). Grades are matched with `mark_from >= pct AND mark_upto <= pct`. In practice `mark_from` holds the **upper** bound and `mark_upto` the lower bound (e.g. A+: from 100, upto 90). Divisions use `percentage_from >= pct AND percentage_to <= pct` in the same way.

```sql
-- Marks of one student in one exam
SELECT sub.name, sub.code, es.max_marks, es.min_marks, r.attendence, r.get_marks
FROM exam_group_class_batch_exam_students est
JOIN exam_group_exam_results r ON r.exam_group_class_batch_exam_student_id = est.id
JOIN exam_group_class_batch_exam_subjects es ON es.id = r.exam_group_class_batch_exam_subject_id
JOIN subjects sub ON sub.id = es.subject_id
WHERE est.exam_group_class_batch_exam_id = :exam_id AND est.student_session_id = :student_session_id;
```

**Online exams** work separately:

- `onlineexam` has questions from the question bank `questions`, linked through `onlineexam_questions` with `marks` and `neg_marks`.
- Students are assigned through `onlineexam_students (student_session_id)`.
- Each attempt is a row in `onlineexam_attempts`.
- Answers go to `onlineexam_student_results (select_option, marks)`. Descriptive answers are graded by hand.
- `onlineexam_students.rank` and `onlineexam.is_rank_generated` hold the ranking.

---

## 5. Payroll generation

`controllers/admin/Payroll.php` and `models/Payroll_model.php`:

1. **Search staff** for a month and year: `Payroll_model::searchEmployee()` joins `staff`, `staff_roles`, `roles`, `staff_designation`, `department` and LEFT JOIN `staff_payslip`. The status comes from `config/payroll.php` (`generated`, `paid`, `unpaid`, `not_generate`).
2. **Create**: the form shows `staff.basic_salary` and attendance counts per `staff_attendance_type` for that month (`Payroll_model::count_attendance_obj()` runs `COUNT(*) FROM staff_attendance WHERE staff_id, MONTH(date), YEAR(date), staff_attendance_type_id`).
3. **Generate**: `Payroll.php::payslip()` (~line 369) inserts `staff_payslip {staff_id, basic, total_allowance, total_deduction, tax, net_salary, month, year, status, payment_date, leave_deduction=0}` via `createPayslip()`, but only if `checkPayslip()` finds no payslip for that staff, month and year. The check is in PHP only; there is no unique key. `editpayroll()` (~line 154) updates an existing payslip and also sets `generated_by` = staff id. Each allowance becomes a `payslip_allowance` row with `cal_type='positive'`, and each deduction a row with `cal_type='negative'`.
4. **Pay**: `paymentSuccess()` updates the payslip with `payment_mode`, `payment_date`, `remark` and `status='paid'`. **No row is written to `expenses`.** Payroll does not flow into the finance module automatically. The expense reports read `staff_payslip` directly (`Payroll_model::getbetweenpayrollReport()`).
5. **Revert or delete**: `revertPayslipStatus()` and `deletePayslip()`. Deleting cascades to `payslip_allowance`.

```sql
SELECT p.month, p.year, s.employee_id, CONCAT(s.name,' ',s.surname) AS staff, p.basic,
       p.total_allowance, p.total_deduction, p.tax, p.net_salary, p.status
FROM staff_payslip p JOIN staff s ON s.id = p.staff_id
WHERE p.year = '2025' AND p.month = 'April';   -- month is stored as a month NAME string
```

---

## 6. Promotion to the next session

`controllers/admin/Stdtransfer.php::promote()` (lines 58-134). For each selected student it reads `result_<id>` (`pass`/`fail`) and `next_working_<id>` (`countinue`/`leave`, spelled this way in the code):

| Result | Next | DB effect |
|---|---|---|
| pass | continue | `Student_model::add_student_session()` inserts `student_session {student_id, class_id = promoted class, section_id = promoted section, session_id = target session, transport_fees = 0, fees_discount = 0}` |
| fail | continue | same, but with the **current** class and section, which repeats the year in the new session |
| any | leave | `Studentsession_model::updatePromote()` sets `is_leave = 1` on the current-session row. `Student_model::alumni_student_status()` sets `is_alumni = 1` on the current-session row. |

Important consequences:

- The old `student_session` row is **kept unchanged**. History, fees, attendance and marks remain attached to it.
- The new row has **no** transport pickup point, hostel room, fee groups or discounts. These must be assigned again in the new session. Unpaid balances are carried forward separately (section 8).
- Because `add_student_session()` upserts on `(session_id, student_id)`, promoting a student twice into the same target session overwrites the class and section.
- Alumni are students whose `student_session.is_alumni = 1`. Extra alumni data goes into `alumni_students`, and alumni events into `alumni_events`.

```sql
-- Where was a student each year?
SELECT se.session, c.class, sec.section, ss.is_leave, ss.is_alumni
FROM student_session ss
JOIN sessions se ON se.id = ss.session_id
JOIN classes c ON c.id = ss.class_id
JOIN sections sec ON sec.id = ss.section_id
WHERE ss.student_id = :student_id ORDER BY se.session;
```

---

## 7. Online admission to enrolled student

1. **Public form** (`controllers/Welcome.php` ~598, `Onlinestudent_model::add()`): inserts `online_admissions` with a generated `reference_no`, `class_section_id` and `form_status`. Custom fields go to `online_admission_custom_field_value`. `online_admission_fields` decides which fields are shown.
2. **Form fee** (optional, when `sch_settings.online_admission_payment` is set): the gateway flow uses `gateway_ins` with `online_admission_id`. On success it inserts `online_admission_payment (online_admission_id, paid_amount, payment_mode, transaction_id)` and sets `online_admissions.paid_status = 1` (`Gateway_ins_model::onlineAdmissionStatus()`, `Onlinestudent_model::paymentSuccess()`).
3. **Enroll**: admin clicks "enroll" in `controllers/admin/Onlinestudent.php` (~line 243), which calls `Onlinestudent_model::update($data, $fee_session_group_id, $transport_feemaster_id, $discount_id, 'enroll')`. This runs in one transaction (`trans_begin`/`trans_commit`):
   - It generates `admission_no` with the auto-number settings and aborts if the number already exists (`check_adm_exists`).
   - Inserts `students` with a copy of the applicant columns and `created_by` = admin staff id.
   - Resolves `class_sections` to class and section, then inserts `student_session (current session, route_pickup_point_id, vehroute_id)`.
   - `assign_bulk_fees()`, then `allotdiscount()`, then `Studenttransportfee_model::add()`. This is the same as manual admission.
   - Inserts `users` rows for the student and parent, and sets `students.parent_id`.
   - Updates `online_admissions.is_enroll = 1`.
4. After enrolment the controller copies custom field values into `custom_field_values` with `belong_table_id = students.id`. `online_admissions` is kept as the record of the application. There is no FK from `students` back to it.

---

## 8. Fees carry-forward (previous session balance)

`controllers/admin/Feesforward.php` together with `Studentfeemaster_model::addPreviousBal()`. The group and type names come from `config/ci-blog.php`: `ci_balance_group = 'Balance Master'` and `ci_balance_type = 'Previous Session Balance'`.

1. **Compute balances**: `Feesforward::findPreviousBalanceFees($prev_session, $class, $section)` gets students who have a `student_session` in both the previous and the current session (`Student_model::getPreviousSessionStudent`). For each previous `student_session_id` it runs `getPreviousStudentFees()` and computes

   `balance = SUM(fee line amounts) - SUM(amount_detail[*].amount) - SUM(amount_detail[*].amount_discount)`

   Fines are ignored. If balances were already forwarded, it shows the existing `student_fees_master.amount` instead (`getBalanceMasterRecord`).
2. **Save**: the admin can edit the amounts and picks a due date. Then `addPreviousBal($student_data, $due_date)` runs inside a transaction:
   - Finds or creates `fee_groups` "Balance Master" with `is_system = 1`, and `feetype` "Previous Session Balance" with `is_system = 1`.
   - Finds or creates the `fee_session_groups` row for this group in the **current** session (`group_exists`).
   - Finds or creates or updates a single `fee_groups_feetype` line in that group, with `due_date` set. Its `amount` is **not** used.
   - Inserts or updates `student_fees_master {student_session_id = current-session enrolment, fee_session_group_id = balance group, amount = carried balance, is_system = 1}`.
3. **Collection**: when fees are read, `is_system != 0` makes the code replace the line amount with `student_fees_master.amount` (`Studentfeemaster_model::getStudentFees()` ~248 and ~295, `getPreviousStudentFees()` ~1080). Payments against the balance go into `student_fees_deposite` like any other fee line.

```sql
-- Carried-forward balances in the current session
SELECT s.admission_no, sfm.amount AS carried_balance
FROM student_fees_master sfm
JOIN fee_session_groups fsg ON fsg.id = sfm.fee_session_group_id
JOIN fee_groups fg ON fg.id = fsg.fee_groups_id AND fg.is_system = 1
JOIN student_session ss ON ss.id = sfm.student_session_id
JOIN students s ON s.id = ss.student_id
WHERE fsg.session_id = :current_session;
```

---

## 9. Other flows in brief

| Flow | Tables (in order) | Code |
|---|---|---|
| Homework | `homework` (class, section, subject_group_subject, session) -> `submit_assignment` (student upload) -> `homework_evaluation` (marks/status per student_session) | `Homework_model` |
| Lesson plan | `lesson` (subject_group_subject + subject_group_class_section) -> `topic` (status/complete_date) -> `subject_syllabus` (delivery plan, `created_for` = teacher) -> `lesson_plan_forum` | `Lessonplan_model`, `Syllabus_model` |
| Library | `libarary_members` (member_type student/teacher, member_id) -> `book_issues` (book_id, member_id, is_returned) against `books.qty` | `Librarymember_model`, `Bookissue_model` |
| Inventory | `item_stock` (stock in) and `item_issue` (issue to staff, `is_returned`). Stock on hand = SUM(item_stock.quantity) - SUM(issued, not returned). | `Itemstock_model`, `Itemissue_model` |
| Transport | `transport_route` -> `route_pickup_point` (per session, with fee) -> `vehicle_routes`. Students link via `student_session.route_pickup_point_id`/`vehroute_id` and are charged via `student_transport_fees`. | `Route_model`, `Studenttransportfee_model` |
| Hostel | `hostel` -> `hostel_rooms` (room_type, cost_per_bed). Students link via `student_session.hostel_room_id` (and `students.hostel_room_id`). No hostel fee table: hostel fees must be set up as normal fee groups. | `Hostelroom_model` |
| Notices | `send_notification` -> `notification_roles` (roles) -> `read_notification` (read receipts) | `Notification_model` |
| Messaging | `messages` (+ `email_attachments`) using `email_template`/`sms_template`. Scheduled sends use `is_schedule`/`schedule_date_time` and are sent by the cron. | `Messages_model`, `controllers/Cron.php` |
| Audit | Nearly every model calls `$this->log($message, $record_id, $action)`, which writes `logs` (user_id = staff.id, ip, platform, agent) | `core/MY_Model.php::log()`, read by `Audit_model` |
