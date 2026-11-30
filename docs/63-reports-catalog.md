# 63 — Reports Catalog

This page lists every report reachable from the **Reports** menu (`sidebar_menus.id=26`), plus report pages that live inside individual modules. For each report it gives the URL, the RBAC privilege, the filters and the model method that supplies the data.

Finance reports are listed only briefly here. The fee-calculation logic is covered in the finance docs.

## 1. Architecture

- **Controllers:**
  - `application/controllers/Report.php` (2,447 lines, 70 actions): student information, library, inventory, online exams, lesson plan, HR and alumni.
  - `application/controllers/Attendencereports.php` (668 lines).
  - `application/controllers/Financereports.php` (1,318 lines).
  - Module controllers for exam rank, payroll, hostel, transport, homework, user log and audit.
- **Landing pages:** each Reports sub-menu opens a category page that shows a grid of report links. The grid is a partial:
  - `views/reports/_studentinformation.php`, `_finance` (`views/financereports/_finance.php`), `_attendance` (`views/attendencereports/_attendance.php`), `_examinations.php`, `_online_examinations.php`, `_lesson_plan.php`, `_human_resource.php`, `_library.php` and `_inventory.php`.
  - Each link is wrapped in `if ($this->rbac->hasPrivilege('<perm>','can_view'))`.
  - `views/reports/_feescollection.php` has an empty list (unused).
- **Two rendering styles:**
  1. **Classic POST:** the form posts back to the same action, which runs the query and renders a table. Export is done in the browser by DataTables Buttons (copy, Excel, CSV, PDF, print).
  2. **Server-side DataTables:** `…validation` (JSON params) → `initDatatable()` → `dt…list` action → model → `Datatables::generate()`. See `60-frontend-ui-and-themes.md` §7.2.
- **Date filters:** the common "Search Type" dropdown comes from `Customlib::get_searchtype()` (`libraries/Customlib.php:1669`). Options: today, this_week, last_week, this_month, last_month, last_3_month, last_6_month, last_12_month, this_year, last_year and period (custom `date_from`/`date_to`). `Customlib::get_betweendate()` (`:1576`) turns the option into a date range. Some reports also offer `date_type` (`Customlib::date_type()`) and group-by (`get_groupby()`: class, collection, mode).
- **Access control caveat:**
  - Only 6 of the 70 `Report.php` actions check a privilege: `studentreport`, `classsectionreport`, `guardianreport`, `admissionreport`, `logindetailreport` and `alumnireport`. `Attendencereports.php` and `Financereports.php` together have 12 checks.
  - Every other report page and every `dt*` data endpoint is protected only by login and by the landing-page link being hidden.
  - A staff user without the privilege can still open or POST the URL directly. **(Security note.)**

## 2. Student Information reports — landing `report/studentinformation`

| Report | URL (entry → data) | Privilege | Filters | Data source |
|---|---|---|---|---|
| Student Report | `report/studentreport` → `studentreportvalidation` → `dtstudentreportlist` (`Report.php:2012-2128`) | `student_report` | class (required), section, category, gender, RTE | `Student_model::searchdatatableByClassSectionCategoryGenderRte` |
| Class & Section Report | `report/classsectionreport` (`:2130`) | `student_report` | — | `Classsection_model::getClassSectionStudentCount` |
| Guardian Report | `report/guardianreport` (`:2146`) | `guardian_report` | class, section | `Student_model::studentGuardianDetails` / `searchGuardianDetails` |
| Student History | `report/admissionreport` → `admissionsearchvalidation` → `dtadmissionreportlist` (`:2192-2302`) | `student_history` | class, admission year | `Student_model::admissionYear`, `searchdatatablebyAdmissionDetails`, `studentSessionDetails` |
| Student Login Credential | `report/logindetailreport` → `searchloginvalidation` → `dtcredentialreportlist` (`:2304-2388`) | `student_login_credential_report` (page only) | class, section | `Student_model::getdtforlogincredential` + `User_model::getUserLoginDetails`. **The report shows the student's username and password**, so passwords are stored in a recoverable form. |
| Parent Login Credential | `report/parentlogindetailreport` → `dtparentcredentialreportlist` (`:2390-2447`) | link: `student_login_credential_report`; controller: **none** | class, section | `User_model::getParentLoginDetails`. Also shows **parent passwords**. |
| Class Subject Report | `report/class_subject` (`:298`) | `class_subject_report` (link) | class, section | `Subjecttimetable_model::getSubjectByClassandSection` |
| Admission Report | `report/admission_report` → `searchreportvalidation` → `dtadmissionreport` (`:330, 347, 1350`) | `admission_report` (link) | search type / date range | `Student_model::admission_report` |
| Sibling Report | `report/sibling_report` (`:374`) | `sibling_report` (link) | class, section | `Student_model::sibling_reportsearch`, `sibling_report` |
| Student Profile | `report/student_profile` (`:823`) | `student_profile` (link) | class, section | `Student_model::student_profile` (column set follows System Fields) |
| Student Gender Ratio | `report/boys_girls_ratio` (`:1210`) | `student_gender_ratio_report` (link) | — | `Student_model::student_ratio` |
| Student–Teacher Ratio | `report/student_teacher_ratio` (`:1244`) | `student_teacher_ratio_report` (link) | — | `Student_model::student_ratio`, `count_classteachers` |
| Online Admission Report | `report/online_admission_report` → `checkvalidation` → `dtonlineadmissionreportlist` (`:1922-2010`) | `online_admission_report` (link) | class, section, status | `Student_model::getonlineadmissionreport` |

## 3. Finance reports — landing `financereports/finance` (brief)

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Balance Fees Statement | `financereports/reportduefees` (+ `printreportduefees`) | `balance_fees_statement` | class, section | `Studentfeemaster_model::getStudentDueFeeTypesByDate`, `studentDepositByFeeGroupFeeTypeArray`, `getStudentTransportFees` |
| Daily Collection Report | `financereports/reportdailycollection` (+ `feeCollectionStudentDeposit` detail) | `daily_collection_report` | date_from, date_to | `Studentfeemaster_model::getCurrentSessionStudentFees`, `getFeesDepositeByIdArray` |
| Fees Statement | `financereports/reportbyname` | `fees_statement` | class, section, student | `Studentfeemaster_model::getStudentFeesByClassSectionStudent` |
| Balance Fees Report | `financereports/studentacademicreport` | `balance_fees_report` | search type, class, section | `Student_model::searchByClassSectionWithSession`, `Studentfeemaster_model::getTransStudentFees` |
| Balance Fees Report with Remark | `financereports/duefeesremark` (+ `printduefeesremark`) | `balance_fees_report_with_remark` | class, section | `Studentfee_model::getDueStudentFeesByDateClassSection` |
| Fees Collection Report | `financereports/collection_report` | link: `fees_collection_report`; controller: `collect_fees` | search type, collected by, fee type, group by, class, section | `Studentfeemaster_model::getFeeCollectionReport`, `get_feesreceived_by` |
| Online Fees Collection | `financereports/onlinefees_report` | `online_fees_collection_report` (link) | search type | `Studentfeemaster_model::getOnlineFeeCollectionReport` |
| Income Report | `financereports/income` → `searchreportvalidation` → `getincomelistbydt` | `income_report` (link) | search type / dates | `Income_model::search` |
| Expense Report | `financereports/expense` → `getexpenselistbydt` | `expense_report` (link) | search type / dates | `Expense_model::search` |
| Payroll Report | `financereports/payroll` | `payroll_report` (link) | search type | `Payroll_model::getbetweenpayrollReport` |
| Income Group Report | `financereports/incomegroup` → `getgroupreportparam` → `dtincomegroupreport` | `income_group_report` (link) | search type, income head | `Income_model::searchincomegroup` |
| Expense Group Report | `financereports/expensegroup` → `dtexpensegroupreport` | `expense_group_report` (link) | search type, expense head | `Expensehead_model::searchexpensegroup` |
| Online Admission Fees Collection | `financereports/onlineadmission` | `online_admission` | search type | `Onlinestudent_model::getOnlineAdmissionFeeCollectionReport` |
| Income/Expense Balance Report | `financereports/incomeexpensebalancereport` | (link has no separate check) | search type | `Income_model::incomeexpensebalancereport` |

## 4. Attendance reports — landing `attendencereports/attendance`

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Attendance Report (monthly class register) | `attendencereports/classattendencereport` (`Attendencereports.php:116`) | `attendance_report` | class, section, month, year | `Stuattendence_model::searchAttendenceReport`, `attendanceYearCount`; `Student_model::searchByClassSection` |
| Student Attendance Type Report | `attendencereports/attendancereport` (`:247`) | `student_attendance_type_report` (link) | class, section, attendance type, search type | `Stuattendence_model::student_attendences`, `checkholidatbydate` |
| Daily Attendance Report | `attendencereports/daily_attendance_report` (`:354`) | `daily_attendance_report` (link) | date | `Stuattendence_model::get_attendancebydate` |
| Student Day-wise Attendance | `attendencereports/daywiseattendancereport` (`:74`) | `attendance_report` | class, section, date, attendance mode | `Stuattendence_model::searchAttendenceClassSectionWithMode` |
| Staff Day-wise Attendance | `attendencereports/staffdaywiseattendancereport` (`:37`) | `attendance_report` | role, date, attendance mode | `Staffattendancemodel::searchAttendenceUserTypeWithMode` |
| Staff Attendance Report (monthly) | `attendencereports/staffattendancereport` (`:417`) | `staff_attendance_report` | role, month, year | `Staffattendancemodel::searchAttendanceReport`, `attendanceYearCount` |
| Period Attendance by Month (class) | `attendencereports/reportbymonth` (`:624`) | `student_period_attendance_report` (link) | class, section, subject, month, year | `Studentsubjectattendence_model::getStudentsMontlyAttendence` |
| Period Attendance by Month (student) | `attendencereports/reportbymonthstudent` (`:579`) | same | class, section, student, subject, month | `Studentsubjectattendence_model::getStudentMontlyAttendence` |
| Biometric Attendance Log | `attendencereports/biometric_attlog` (`:532`, paginated) | `biometric_attendance_log` (link) | — | `Stuattendence_model::biometric_attlog`, `biometric_attlogcount` |

Which student attendance reports appear depends on `sch_settings.attendence_type` (day-wise vs period-wise). See `62-system-settings.md` §2.9.

## 5. Examinations

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Rank Report | `admin/examresult/rankreport` (`controllers/admin/Examresult.php:503`; landing `admin/examresult/examinations`) | `rank_report` | exam group, exam, session, class, section, marksheet template | `Examgroupstudent_model::searchExamStudents`, `Batchsubject_model::getExamSubjects`, `Examresult_model::getStudentResultByExam`, `Grade_model::getByExamType` |

## 6. Online Examinations — landing (sub-menu URL) `admin/onlineexam/report`

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Result Report (exam-wise) | `admin/onlineexam/report` → `dtreportlist` (`Onlineexam.php:1051,1172`) | `online_exam_wise_report` | exam, class, section | `Onlineexamresult_model::getStudentByExam` |
| Exams Report | `report/onlineexams` → `getformparameter` → `dtexamreportlist` (`Report.php:544,1462`) | `online_exams_report` (link) | search type, date type, dates | `Onlineexam_model::onlineexamReport` |
| Student Exams Attempt Report | `report/onlineexamattend` → `dtexamattemptreport` (`:603,1542`) | `online_exams_attempt_report` (link) | search type, date type, dates | `Onlineexam_model::onlineexamatteptreport` |
| Exams Rank Report | `report/onlineexamrank` (`:615`) | `online_exams_rank_report` (link) | exam, class, section | `Onlineexam_model::searchAllOnlineExamStudents`, `Onlineexamresult_model::getResultByStudent` |
| (legacy) Online exam result | `report/onlineexamsresult` (`:558`) | — | — | `Onlineexam_model::onlineexamReport` |

## 7. Lesson Plan — landing `report/lesson_plan`

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Syllabus Status Report | `report/lesson_plan` (`Report.php:939`) | `syllabus_status_report` (link) | class, section, subject group | `Lessonplan_model::getsubject_group_class_sectionsId`, `Syllabus_model::get_subjectstatus`, `get_subjectsyllabussreport`, `get_topicbylessonid` |
| Subject Lesson Plan Report (teacher syllabus status) | `report/teachersyllabusstatus` (`:1040`) | `teacher_syllabus_status_report` (link) | class, section, subject group, subject | `Syllabus_model::get_subjectteachersreport`, `get_subjectsyllabusbyid` |

## 8. Human Resource — landing `report/human_resource`

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Staff Report | `report/staff_report` (`Report.php:870`) | `staff_report` (link) | search type (joining date), staff status, role, designation | `Staff_model::staff_report`, custom fields from `Customfield_model::get_custom_fields` |
| Payroll Report | `admin/payroll/payrollreport` (`controllers/admin/Payroll.php:605`) | `payroll_report` | month, year, role | `Payroll_model::getpayrollReport`, `payrollYearCount` |

## 9. Homework — sub-menu `homework/homeworkordailyassignmentreport`

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Homework Report | `homework/homeworkreport` (`controllers/Homework.php:1012`) | `homework` (sub-menu) | class, section, subject group, subject | `Homework_model::search_dthomeworkreport` |
| Homework Evaluation Report | `homework/evaluation_report` → `getreport/<id>` (`:702,752`) | `homehork_evaluation_report` (sic, in sub-menu permissions) | class, section, subject group, subject | `Homework_model::search_homework`, `getEvaluationReport` |
| Daily Assignment Report | `homework/dailyassignmentreport` → `searchdailyassignmentreport` → `dailyassignmentdetails` (`:1075-1200`; detail partial `views/reports/_dailyassignmentdetails.php`) | `daily_assignment` | class, section, subject group, subject; detail: student, search type | `Homework_model::dailyassignmentreport`, `assignmentdetails` |

## 10. Library — landing `report/library`

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Book Issue Report | `report/studentbookissuereport` → `getbookissueparameter` → `dtbookissuereportlist` (`Report.php:433,1666`) | `book_issue_report` (link) | search type, date type, dates | `Bookissue_model::studentBookIssue_report` |
| Book Due Report | `report/bookduereport` → `dtbookduereportlist` (`:445,1755`) | `book_due_report` (link) | search type, dates | `Bookissue_model::bookduereport` |
| Book Inventory Report | `report/bookinventory` → `dtbookinventoryreportlist` (`:458,1843`) | `book_inventory_report` (link) | search type, dates | `Book_model::bookinventory` |
| Book Issue Return Report | `admin/book/issue_returnreport` → `dtbookissuereturnreportlist` (`controllers/admin/Book.php:334,398`) | `book_issue_return_report` | search type, dates | `Bookissue_model::getissuereturnMemberBooks` |

## 11. Inventory — landing `report/inventory`

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Stock Report | `report/inventorystock` → `getinventorylist` (`Report.php:667,1308`) | `stock_report` (link) | — | `Itemstock_model::get_currentstock`, `Item_model::getItemAvailable` |
| Add Item Report | `report/additem` → `getadditemlistbydt` (`:678,691`) | `add_item_report` (link) | search type, dates | `Itemstock_model::get_ItemByBetweenDate` |
| Issue Item Report | `report/issueinventory` → `getissueinventorylistbydt` (`:734,763`) | `issue_item_report` (link) | search type, dates | `Itemissue_model::get_IssueInventoryReport` |

## 12. Transport, Hostel, Alumni, User Log, Audit

| Report | URL | Privilege | Filters | Data source |
|---|---|---|---|---|
| Student Transport Report | `admin/route/studenttransportdetails` (`controllers/admin/Route.php:93`) | `transport_report` (sub-menu) | class, section, route, pickup point, vehicle | `Route_model::searchTransportDetails` |
| Student Hostel Report | `admin/hostelroom/studenthosteldetails` → `dthostellist` (`controllers/admin/Hostelroom.php:134,176`) | `hostel_report` (sub-menu) | class, section, hostel | `Hostel_model` (DataTables) |
| Alumni Report | `report/alumnireport` (`Report.php:1140`) | `alumni_report` | session, class, section, or admission-no text search | `Student_model::search_alumniStudentReport`, `search_alumniStudentbyAdmissionNoReport` |
| User Log | `admin/userlog` → `getDatatable`, `getStudentDatatable`, `getParentDatatable`, `getStaffDatatable`; `delete` clears the log (`controllers/admin/Userlog.php`) | `user_log` (sub-menu) | tabs: all/staff/student/parent | `Userlog_model::getAllRecord`, `getByRole`, `getByRoleStaff` (table `userlog`, written at login by `Customlib::setUserLog`) |
| Audit Trail Report | `admin/audit` → `getDatatable`; `delete` truncates (`controllers/admin/Audit.php`) | `audit_trail_report` (sub-menu) | — | `Audit_model::getAllRecord`, `audittrail_delete` (table `logs`, written by `MY_Model::log()` at `core/MY_Model.php:41`) |

## 13. Legacy / non-menu report endpoints in `Report.php`

These are not linked from the menu. Several call `$this->m_pdf->pdf`, which does not exist on the current `M_pdf` library, so they are expected to **fatal** (see 60 §8):
- `pdfStudentFeeRecord`, `pdfByInvoiceNo`, `pdfDepositeFeeByStudent/<id>` and `pdfStudentListByText`
- `marksreport`, `pdfStudentListByClassSection`, `pdfStudentListDifferentCriteria` and `pdfStudentListByClass`
- `transactionSearch` and `pdfExamschdule`

They use views `views/reports/students_detail.php`, `pdfinvoiceno.php`, `pdfStudentDeposite.php`, `pdfStudentList*.php`, `marksreport.php`, `transactionSearch.php` and `examSchedule.php`.

Other legacy or unused actions:
- `feescollectionreport`, `gerenalincomereport` and `get_betweendate` (renders `views/reports/betweenDate.php`). `gerenalincomereport` is a misnamed book inventory query.
- `finance` in `Report.php` duplicates `Financereports::finance`.

## 14. `backend/report/`
Contains only `SourceSansPro-Regular.ttf`. No PHP reference to it was found. It is probably used by a CSS `@font-face` for printed reports, or not at all. **(Uncertain.)**

## 15. Adding a new report (developer recipe)
1. Add the actions to `Report.php`, or to the module controller: a page action (`layout/header` + view + `layout/footer`), a `…validation` action that returns `{status, params}`, and a `dt…` action that returns DataTables JSON.
2. Add a model method that uses `$this->datatables` (query-builder mode, not raw-query mode, because of the SQL injection risk noted in 60 §7.2).
3. Add a `<li>` to the right `views/reports/_<category>.php`, wrapped in a new `hasPrivilege()` check. **Also check the privilege inside the controller actions.**
4. Add the privilege row to `permission_category` and append it to the category sub-menu's `access_permissions` in `sidebar_sub_menus`.
5. Add the language keys to every `application/language/*/app_files/system_lang.php`.
