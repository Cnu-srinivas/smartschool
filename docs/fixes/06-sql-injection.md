# 06 - SQL injection fixes (models and Datatables library)

Scope: every file in `application/models/` except the fee/payment models (`Studentfeemaster_model`, `Studentfee_model`, `Feediscount_model`, `Gateway_ins_model`, `Fee*`, `Feereminder_model`, `Transportfee_model`, `Studenttransportfee_model`, `OfflinePayment_model`, `Paymentsetting_model`, `StudentAppliedDiscount_model` was reviewed only), `Class_section_time_model` and `User_model`. Also `application/libraries/Datatables.php`.
Three controller lines outside this scope were also changed because the unsafe SQL fragment is built there, not in the model (see section 2).

## Approach

The app cannot run here, so each change keeps the SQL the same apart from escaping:

| Context in the SQL string | Fix used | Why it keeps the same behaviour |
|---|---|---|
| Value already inside SQL quotes (`'" . $x . "'`) | `'" . $this->db->escape_str($x) . "'` | The quotes stay where they were. Only the value's contents are escaped. `NULL`/empty still becomes `''`. |
| Value in `LIKE '%...%'` | `escape_str()` (not `escape_like_str()`) | The `%` wildcards stay. A user-typed `%`/`_` still acts as a wildcard, as before. |
| Unquoted value (`id=" . $id`) | `$this->db->escape($x)` | Numbers become quoted strings (`'5'`). MySQL compares these the same way against integer columns. |
| Unquoted value compared with a **varchar** column (`online_admissions.reference_no`, `users.childs`) | `is_numeric($x) ? $x : $this->db->escape($x)` | Numeric input keeps the original numeric comparison. Anything else is quoted. |
| `IN (...)` lists | `implode(',', array_map(array($this->db, 'escape'), $list))`. Comma-separated strings are `explode`d first. | Same members, each one escaped. |
| ORDER BY direction / LIMIT from POST (Datatables raw mode) | Whitelist `asc`/`desc`; `(int)` cast for LIMIT | Valid requests produce identical SQL. |

Query-builder `where()`/`join()` strings that now contain a quoted literal were checked against CI 3.1.13. `protect_identifiers()` returns any fragment that contains `'` unchanged, and `_is_literal()` treats quoted values as literals. The compiled SQL is therefore unchanged apart from the escaping.

## 1. Functions changed (models and library)

| File : function | Input source (traced) | Fix |
|---|---|---|
| Leaverequest_model : myallotedLeaveType | POST `leave_type`, `empname` (admin/Leaverequest) inside `select(..., false)` sub-select | `escape()` on `$leave_type_id`, `$id` |
| Bookissue_model : getAvailQuantity, checkAvailQuantity | POST `book_id` | `escape($id)` |
| Bookissue_model : checkBookIssuedOrNot | POST `book_id`, `member_id` | `escape()` both |
| Bookissue_model : studentBookIssue_report, bookduereport | raw `$_POST['members_type']`, dates | `escape_str()` inside quotes |
| Bookissue_model : getissuereturnMemberBooks, dueforreturn, forreturn | date range | `escape_str()` |
| Item_model : get, getItemAvailable | URI segment / GET `item_id` | `escape($id)` |
| Chatuser_model : searchForUser | POST `keyword`, chat ids | `escape_str()` in LIKE, `escape()` ids |
| Chatuser_model : myUser, getLastMessages, getChatUserDetail, myChatAndUpdate, getMyID, getChatNotification, getUpdatedchat | POST `chat_connection_id`, `last_chat_id`, ids | `escape()` |
| Chatuser_model : mynewuser | POST `users[]` | each element `escape_str()` inside the existing quoted `NOT IN ('..')` |
| Hostelroom_model : searchHostelDetails | POST `class_id`, `section_id`, `hostel_name` | `escape_str()` |
| Notification_model : get | POST `message_id` | `escape($id)`, role id `escape()` |
| Notification_model : getUnreadStudentNotification | session student id | `escape()` |
| Notification_model : countUnreadNotificationStudent, countUnreadNotificationParent | server date | `escape_str()` (defensive) |
| Staff_model : getEmployee | POST `role` (admin/staff/getEmployeeByRole) | already QB-bound. The result rows now **drop `password` and `verification_code`** (item 4). No caller reads those keys. |
| Staff_model : getBirthDayStaff | date param | `escape_str()` |
| Staff_model : getByVerificationCode | URL reset code (Site.php) | `escape_str()` |
| Staff_model : remove | URL segment | `escape($id)` in `IN (...)` |
| Staff_model : searchFullText | `$active` interpolated `'$active'` | `escape_str()` (search term was already escaped) |
| Staff_model : get_staff_list | staff id array | each id `escape()` |
| Staffattendancemodel : searchAttendanceReport | POST role name (`roles.name = '$user_type'`) | `escape_str()` |
| Student_model : remove | URL segment | `escape_str()` in LIKE patterns; numeric-aware comparison for `childs =` |
| Student_model : searchNonPromotedStudents | POST class/section/session/promote ids | `escape()` |
| Student_model : getPreviousSessionStudent | ids | `escape()` |
| Student_model : getStudentListBYStudentsessionID | id array | each id `escape()` |
| Student_model : studentSessionDetails, getStudentSession | student id | `escape()` |
| Student_model : count_classteachers | class/section ids | `escape()` |
| Student_model : getBirthDayStudents, biometric_attendance | date / session | `escape_str()` |
| Student_model : getStudentBy_class_section_id, searchByClassSection, admission_report, searchNameLike, getdisableStudent, disablestudentFullText (teacher class/section filter `$query_string`) | class/section ids from `customlib->get_myClassSection()` | `escape()` (defensive) |
| Examresult_model : getStudentExamResultByStudent | `$exam_schedule` list (no callers found) | escaped IN list |
| Examstudent_model : searchExamStudents, getStudentsAdmitCardByExamAndStudentID | exam id | `escape()` |
| Examgroup_model : getExamGroupConnection | exam group id | `escape()` |
| Batchsubject_model : examGroupExamResult, attempt_exam_students | class/batch/exam ids | `escape()` |
| Batchsubject_model : check_batch_subject_exists | form values. Previously used `escape_str()` **outside** quotes. | `escape()` |
| Onlinestudent_model : getidbyrefno | reference number on the public `welcome` online-admission pages | numeric-aware `escape()` |
| Onlinestudent_model : gethousename, gettransactionid, gettransactionpaidamount | ids | `escape()` |
| Onlinestudent_model : editguardianfield | POST `status` | `escape()` |
| Onlinestudent_model : check_data_exists, update, getOnlineAdmissionFeeCollectionReport, getstudentlist | email, dates, class filter | `escape_str()` / `escape()` |
| Resume_model : get_student_work_experience, get_student_education, get_student_skills, get_student_reference | URL / session student id in `IN ($student_id)` | escaped IN list |
| Resume_model : editguardianfield | POST `status` | `escape()` |
| Onlineexam_model : searchOnlineExamStudents, searchAllOnlineExamStudents | exam id in join | `escape()` |
| Homework_model : get_not_submitted_homework | homework id | `escape()` |
| Content_model : getContentByRole, getListByCategoryforUser, getListByforUser | category, role, class/section ids | `escape_str()` / `escape()` |
| Sharecontent_model : getOtherStaffsharelist, getSharedUserBySharedID, getStudentsharelist, getParentsharelist | ids | `escape()` / `escape_str()` |
| Subjecttimetable_model : getSubjectByClassandSectionDay, getTeacherByClassandSection, getSubjectByClassandSection | POST/GET class & section ids | `escape()` |
| Studentsubjectattendence_model : searchByStudentAttendanceByDate, searchByStudentsAttendanceByDate | subject id, student id | `escape()` |
| StudentAttendaceSetting_model : getClassWiseAttendanceSetting | class id | `escape()` |
| Stuattendence_model : studentattendance, student_attendence_bw_date, getTodayDayAttendance, getmalefemalecount, student_attendences | ids, dates, gender, count | `escape()` / `escape_str()` |
| Route_model : getClass, getSection, searchTransportDetails | ids / class filter | `escape()` |
| Role_model : getPermissions; Rolepermission_model : getPermissionWithSelectedByRole; Userpermission_model : getUserPermission | role / group / staff id | `escape()` |
| Session_model : getPreSession | session id | `escape()` |
| Teacher_model : get_teacherrestricted_modesections, my_classes, get_classbysubject_group_id, get_subjectby_staffid, get_examsubjects, get_subjectby_classid, get_teacherrestricted_mode, get_daywiseattendanceclass, get_teacherrestricted_modeallsections | class id param, staff/session ids | `escape()` / `escape_str()` |
| Teachersubject_model : getSubjectByClsandSection | staff id | `escape()` |
| Classteacher_model : classbysubjectteacher | staff id | `escape_str()` |
| Addons_model : getAddonVersions | addon id / version (DB) | `escape()` / `escape_str()` |
| Module_model : getPermissionByModulename | module short code | `escape_str()` |
| Admin_model : read_user_information, readByEmail, getAdminByCode, change_password, getAllEnquiryCount | email, reset code, id, dates | `escape_str()` |
| Chat_model : get_chat, conversation_staff, conversation_student, conversation_parent, conversation_seen, conversation, conversation_forstudent, conversation_forparent | sender/receiver ids in `where()` strings | `escape_str()` |
| Cms_media_model : getSlug | slug | `escape_str()` (both the `=` and the `LIKE` branch) |
| Apply_leave_model : get; Lessonplan_model : gettopiclist, getlessonlist | teacher class/section filter | `escape()` |
| Book_model : bookinventory, bookoverview; Itemissue_model : get_IssueInventoryReport; Itemstock_model : get_currentstock, get_ItemByBetweenDate; Expense_model : getExpenseHeadData; Income_model : getIncomeHeadsData, incomeexpensebalancereport; Payroll_model : getbetweenpayrollReport | date range | `escape_str()` |
| **Datatables.php : generate (raw-query mode)** | `where()`/`or_where()` values; POST `order[].dir`; POST `start`/`length` | values `escape_str()` inside their quotes; direction whitelisted to `asc`/`desc`; LIMIT values `(int)` |

That is 135 model functions and 1 library function.

## 2. Controller lines changed (outside the models folder)

These models take a pre-built SQL fragment, so the fix has to be where the fragment is built. All three are one-line changes.

| File : function | Input | Fix |
|---|---|---|
| controllers/Report.php : staff_report | `$_POST['role']`, `$_POST['designation']` concatenated unquoted (doc 40 B4) | `$this->db->escape()` |
| controllers/Report.php : student_profile | POST `class_id`, `section_id` inside quotes | `$this->db->escape_str()` |
| controllers/Attendencereports.php : attendancereport | POST `attendance_type`, `class_id`, `section_id` unquoted | `$this->db->escape()` |

Other agents are also editing these two controllers. The changes above were re-checked after their edits and are still present.

## 3. Reviewed and judged safe (not changed)

- All pure Query Builder calls (`where('col', $v)`, `where(array)`, `like()`, `where_in()`, `order_by('col', $dir)`, `limit()`). CI escapes the value, validates the direction and casts LIMIT.
- Datatables query-builder mode: ordering goes through `order_by()`, paging through `limit()`, and the search term through `like()`. The column name comes from the developer-defined `orderable` list, indexed by the posted column number.
- Custom-field joins (`custom_field_values as table_custom_N ... custom_field_id = <id>`) in Staff_model and Student_model. The ids and names come from the `custom_fields` table.
- Fragments built from database results: `Customlib::get_myClassSectionQuerystring()` (Classsection_model, Onlineexam_model), and the `GROUP_CONCAT` id lists in Teacher_model, Subjectgroup_model and Subjecttimetable_model.
- `$this->current_session` (from settings), constant `$condition` fragments (`roles.id != 7`, `is_active=1`, biometric/QR mode flags), and `Calendar_model::getstaffandstudentemail` (UNION of two compiled QB queries).
- `Studentsession_model::getMultiClsSectionByStudentOldSession` (compiled sub-select with bound values).
- Date conditions built in controllers with `date('Y-m-d', ...)`: Report.php admission/exam reports, Homework.php, and `Stuattendence_model::get_attendancebydate`.
- `Staff_model::staff_report`, `Stuattendence_model::student_attendences`, `Student_model::student_profile` / `sibling_report*` / `admission_report`. Their user-controlled parts are now escaped in the controller, or passed as arrays.
- `Payroll_model` search functions (values were already `escape()`d), `Examgroupstudent_model`, `Examschedule_model`, `Alumni_model`, `Attendencetype_model`, `Homework_model` (other queries), and `Examresult_model` (other queries). These already use `escape()`.

## 4. Left unfixed, with reasons

- **`Stuattendence_model::getmalefemalecount`**: `$date` and `$type` are raw SQL fragments, not values, so they cannot be escaped in the model. The function has no callers in the tree. `$gender` is now escaped.
- **Custom field names used as column aliases** (`` `...` as `<custom_fields.name>` ``). These are set by an admin. A backtick in a field name would break the query. Not user input, so left as is.
- **Fee/payment models** (for example `Studentfee_model::getDueStudentFeesByDateClassSection`, doc 33) and `User_model` / `Class_section_time_model` are handled by other agents.
- **`Datatables` raw mode, search term**: it is still escaped with `escape_like_str()` and has no `ESCAPE '!'` clause, so a literal `%`/`_` typed by a user is matched as `!%`. This is existing behaviour, not an injection issue, and was left alone to keep search results the same.
- **`Customlib::get_myClassSectionQuerystring()`** (library outside this scope) concatenates ids. The ids come from the database, so the risk is low. It could be moved to escaped values later.

## 5. Lint

`php -l` (php:8.2-cli) passed on all 47 changed files: 44 models, `libraries/Datatables.php`, `controllers/Report.php` and `controllers/Attendencereports.php`.
