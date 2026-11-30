# 11 - Database tables reference

Every one of the **191 tables** created by `application/controllers/install/database.sql` (Smart School DB version 7.1.0), grouped by module.

How to read the columns:

- **Key columns** - all columns except `id`, `created_at`, `updated_at` (very wide tables are truncated; see the SQL file for the full list). Every table has `id int` as its primary key (AUTO_INCREMENT); `migrations` is the only exception.
- **Relations** - `FK:` = a real `FOREIGN KEY` constraint in the install SQL (section "Constraints for dumped tables", ~line 7890). They are `ON DELETE CASCADE` unless marked otherwise. `Implied:` = a relationship the PHP code relies on but the database does not enforce.
- **Models** - files in `application/models/` that reference the table (found by grep for the table name in quotes, `FROM`/`JOIN`/`INTO`/`UPDATE` clauses, or `table.column` references). The model whose name matches the table is listed first. `(+N)` means N more models also reference it.

See [10-database-overview.md](10-database-overview.md) for conventions and [12-database-data-flows.md](12-database-data-flows.md) for how the tables work together.

## Contents

- [Student information](#student-information) (9)
- [Student CV / resume](#student-cv--resume) (6)
- [Online admission](#online-admission) (4)
- [Academics (sessions, classes, subjects, timetable)](#academics-sessions-classes-subjects-timetable) (11)
- [Attendance and leave (students)](#attendance-and-leave-students) (5)
- [Homework](#homework) (4)
- [Lesson plan](#lesson-plan) (4)
- [Fees](#fees) (15)
- [Online payments](#online-payments) (4)
- [Finance (income and expense)](#finance-income-and-expense) (4)
- [Examinations (exam groups)](#examinations-exam-groups) (13)
- [Online examination](#online-examination) (6)
- [Human resource and payroll](#human-resource-and-payroll) (15)
- [Library](#library) (3)
- [Inventory](#inventory) (6)
- [Transport](#transport) (7)
- [Hostel](#hostel) (3)
- [Communication (notices, email, SMS)](#communication-notices-email-sms) (11)
- [Download center and content](#download-center-and-content) (9)
- [Front office](#front-office) (11)
- [Front CMS (public website)](#front-cms-public-website) (8)
- [Calendar and events](#calendar-and-events) (3)
- [Certificates and ID cards](#certificates-and-id-cards) (3)
- [Alumni](#alumni) (2)
- [Chat](#chat) (3)
- [Settings, security and system](#settings-security-and-system) (22)

## Student information

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `students` | Student master profile (not session-specific) | parent_id, admission_no, roll_no, admission_date, firstname, middlename, lastname, rte, image, mobileno, email, state, city, pincode, ... (+45 more) | Implied: parent_id -> users.id (parent login row); category_id -> categories.id (varchar!); school_house_id -> school_houses.id; hostel_room_id -> hostel_rooms.id; dis_reason -> disable_reason.id; created_by -> staff.id | Student_model, Apply_leave_model, Batchsubject_model, Bookissue_model, Calendar_model (+29) |
| `student_session` | Student enrolment per session: class, section, transport, hostel | session_id, student_id, class_id, section_id, hostel_room_id, vehroute_id, route_pickup_point_id, transport_fees, fees_discount, is_leave, is_active, is_alumni, default_login | FK: session_id -> sessions.id; student_id -> students.id; class_id -> classes.id; section_id -> sections.id; vehroute_id -> vehicle_routes.id (set null); route_pickup_point_id -> route_pickup_point.id (set null); hostel_room_id -> hostel_rooms.id (set null) | Session_model, Student_model, Studentsession_model, Alumni_model, Apply_leave_model (+27) |
| `student_doc` | Uploaded student documents | student_id, title, doc | Implied: student_id -> students.id | Student_model |
| `student_timeline` | Student timeline entries/documents | student_id, title, timeline_date, description, document, status, created_student_id, date | FK: student_id -> students.id<br>Implied: created_student_id -> students.id | Timeline_model |
| `student_edit_fields` | Fields a student may edit in their profile | name, status | - | Student_edit_field_model |
| `categories` | Student categories (e.g. General/OBC) used on admission | category, is_active | - | Category_model, Examgroupstudent_model, Examstudent_model, Feediscount_model, Feegrouptype_model (+10) |
| `school_houses` | School houses | house_name, description, is_active | - | Schoolhouse_model, Houselist_model, Onlinestudent_model, Resume_model, Student_model |
| `disable_reason` | Reasons used when disabling a student | reason | - | Disable_reason_model |
| `student_dashboard_settings` | Widgets shown on student/parent dashboard | name, short_code, is_student, is_parent | - | Student_model |

## Student CV / resume

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `student_educational_details` | Student CV: education entries | course, university, education_year, education_detail, student_id | Implied: student_id -> students.id (stored as varchar) | Resume_model |
| `student_skills_detail` | Student CV: skills | skill_category, skill_detail, student_id | Implied: student_id -> students.id (stored as varchar) | Resume_model |
| `student_work_experience` | Student CV: work experience | institute, designation, year, location, detail, student_id | Implied: student_id -> students.id (stored as varchar) | Resume_model |
| `student_refrence` | Student CV: references (typo in name) | name, relation, age, profession, contact, student_id | Implied: student_id -> students.id | Resume_model |
| `resume_settings_fields` | Toggle list for student-CV fields | name, status | - | Resume_model |
| `resume_additional_fields_settings` | Toggle list for extra student-CV sections | name, status | - | Resume_model |

## Online admission

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `online_admissions` | Public online admission applications | admission_no, roll_no, reference_no, admission_date, firstname, middlename, lastname, rte, image, mobileno, email, state, city, pincode, ... (+46 more) | FK: class_section_id -> class_sections.id; category_id -> categories.id; hostel_room_id -> hostel_rooms.id; school_house_id -> school_houses.id<br>Implied: route_id/vehroute_id -> vehicle_routes.id (transport) | Gateway_ins_model, Onlinestudent_model, Student_model |
| `online_admission_fields` | Which fields appear on the online admission form | name, status | - | Onlinestudent_model |
| `online_admission_custom_field_value` | Custom field values of online admission forms | belong_table_id, custom_field_id, field_value | FK: custom_field_id -> custom_fields.id<br>Implied: belong_table_id -> online_admissions.id | Customfield_model, Onlinestudent_model |
| `online_admission_payment` | Payments made for online admission form fee | online_admission_id, paid_amount, payment_mode, payment_type, transaction_id, note, date, processing_charge_type, processing_charge_value | FK: online_admission_id -> online_admissions.id | Gateway_ins_model, Onlinestudent_model, Student_model |

## Academics (sessions, classes, subjects, timetable)

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `sessions` | Academic sessions (e.g. 2025-26) | session, is_active | Implied: referenced by session_id in ~25 tables; current = sch_settings.session_id | Session_model, Examgroup_model, Examstudent_model, Librarymember_model, Messages_model (+3) |
| `classes` | Class master (e.g. Class 1) | class, is_active | - | Class_model, Apply_leave_model, Batchsubject_model, Book_model, Class_section_time_model (+38) |
| `sections` | Section master (A, B, ...) | section, is_active | - | Section_model, Apply_leave_model, Batchsubject_model, Class_model, Class_section_time_model (+34) |
| `class_sections` | Which sections exist in which class (class x section join) | class_id, section_id, is_active | FK: class_id -> classes.id; section_id -> sections.id | Class_model, Classsection_model, Section_model, Batchsubject_model, Class_section_time_model (+18) |
| `class_section_times` | Default attendance time per class-section | class_section_id, time | FK: class_section_id -> class_sections.id | Class_section_time_model |
| `class_teacher` | Class teacher assignment per session/class/section | session_id, class_id, section_id, staff_id | FK: class_id -> classes.id; section_id -> sections.id; session_id -> sessions.id; staff_id -> staff.id | Class_model, Classteacher_model, Teacher_model, Apply_leave_model, Batchsubject_model (+14) |
| `subjects` | Subject master (theory/practical) | name, code, type, is_active | - | Subject_model, Batchsubject_model, Examgroup_model, Examgroupstudent_model, Examresult_model (+13) |
| `subject_groups` | Subject group per session | name, description, session_id | FK: session_id -> sessions.id | Subjectgroup_model, Homework_model, Lessonplan_model, Messages_model, Syllabus_model |
| `subject_group_subjects` | Subjects inside a subject group | subject_group_id, session_id, subject_id | FK: subject_group_id -> subject_groups.id; session_id -> sessions.id; subject_id -> subjects.id | Subjectgroup_model, Apply_leave_model, Homework_model, Lessonplan_model, Messages_model (+5) |
| `subject_group_class_sections` | Which class-sections use a subject group | subject_group_id, class_section_id, session_id, description, is_active | FK: class_section_id -> class_sections.id; subject_group_id -> subject_groups.id; session_id -> sessions.id | Subjectgroup_model, Lessonplan_model, Subjecttimetable_model, Syllabus_model |
| `subject_timetable` | Class timetable periods (day, time, subject, teacher) | session_id, class_id, section_id, subject_group_id, subject_group_subject_id, staff_id, day, time_from, time_to, start_time, end_time, room_no | FK: class_id -> classes.id; section_id -> sections.id; subject_group_id -> subject_groups.id; subject_group_subject_id -> subject_group_subjects.id; staff_id -> staff.id; session_id -> sessions.id | Subjecttimetable_model, Apply_leave_model, Classteacher_model, Lessonplan_model, Student_model (+3) |

## Attendance and leave (students)

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `attendence_type` | Lookup of student attendance codes (Present, Late, Absent, Holiday, Half Day...) | type, key_value, long_lang_name, long_name_style, is_active, for_qr_attendance, for_schedule | Implied: ids referenced by config/attendence (4=absent, 5=holiday) | Attendencetype_model, Messages_model, Stuattendence_model |
| `student_attendences` | Day-wise student attendance | student_session_id, biometric_attendence, qrcode_attendance, date, attendence_type_id, remark, biometric_device_data, user_agent, in_time, out_time, is_active | FK: attendence_type_id -> attendence_type.id; student_session_id -> student_session.id | Student_model, Attendencetype_model, Class_section_time_model, Stuattendence_model |
| `student_subject_attendances` | Period/subject-wise student attendance | student_session_id, subject_timetable_id, attendence_type_id, date, remark | FK: attendence_type_id -> attendence_type.id; student_session_id -> student_session.id; subject_timetable_id -> subject_timetable.id | Studentsubjectattendence_model |
| `student_attendence_schedules` | Per class-section entry windows for QR/biometric attendance | attendence_type_id, class_section_id, entry_time_from, entry_time_to, total_institute_hour, is_active | Implied: attendence_type_id -> attendence_type.id; class_section_id -> class_sections.id | Stuattendence_model, StudentAttendaceSetting_model |
| `student_applyleave` | Student leave applications | student_session_id, from_date, to_date, apply_date, status, docs, reason, approve_by, approve_date, request_type | FK: student_session_id -> student_session.id; approve_by -> staff.id<br>Implied: request_type 0=student,1=staff applied on behalf | Apply_leave_model |

## Homework

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `homework` | Homework assigned to a class-section-subject | class_id, section_id, session_id, staff_id, subject_group_subject_id, subject_id, homework_date, submit_date, marks, description, create_date, evaluation_date, document, created_by, ... (+1 more) | FK: subject_group_subject_id -> subject_group_subjects.id; class_id -> classes.id; section_id -> sections.id; session_id -> sessions.id; staff_id -> staff.id; subject_id -> subjects.id; evaluated_by -> staff.id; created_by -> staff.id | Homework_model |
| `homework_evaluation` | Per-student homework evaluation/marks | homework_id, student_id, student_session_id, marks, note, date, status | FK: homework_id -> homework.id; student_id -> students.id; student_session_id -> student_session.id | Homework_model |
| `submit_assignment` | Student homework submissions (files/message) | homework_id, student_id, message, docs, file_name | FK: student_id -> students.id; homework_id -> homework.id | Homework_model |
| `daily_assignment` | Student-submitted daily assignments per subject | student_session_id, subject_group_subject_id, title, description, attachment, evaluated_by, date, evaluation_date, remark | FK: student_session_id -> student_session.id; evaluated_by -> staff.id; subject_group_subject_id -> subject_group_subjects.id | Homework_model |

## Lesson plan

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `lesson` | Lesson under a subject for a class-section (lesson plan) | session_id, subject_group_subject_id, subject_group_class_sections_id, name | FK: session_id -> sessions.id; subject_group_subject_id -> subject_group_subjects.id; subject_group_class_sections_id -> subject_group_class_sections.id | Lessonplan_model, Syllabus_model |
| `topic` | Topic under a lesson (completion status) | session_id, lesson_id, name, status, complete_date | FK: session_id -> sessions.id; lesson_id -> lesson.id | Lessonplan_model, Syllabus_model |
| `subject_syllabus` | Lesson-plan entries (topic delivery, date/time, materials) | topic_id, session_id, created_by, created_for, date, time_from, time_to, presentation, attachment, lacture_youtube_url, lacture_video, sub_topic, teaching_method, general_objectives, ... (+3 more) | FK: topic_id -> topic.id; session_id -> sessions.id; created_by -> staff.id; created_for -> staff.id | Syllabus_model, Lessonplan_model |
| `lesson_plan_forum` | Discussion comments on a syllabus/lesson plan entry | subject_syllabus_id, type, staff_id, student_id, message, created_date | FK: subject_syllabus_id -> subject_syllabus.id; student_id -> students.id; staff_id -> staff.id | Syllabus_model |

## Fees

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `feetype` | Fee type master (Tuition, Admission, ...) | is_system, feecategory_id, type, code, is_active, description, session_id, student_session_id, nature | Implied: feecategory_id (legacy, no table); session_id/student_session_id (unused legacy) | Feetype_model, Book_model, Expense_model, Feegrouptype_model, Feemaster_model (+5) |
| `fee_groups` | Fee group master (bundle of fee types) | name, is_system, description, nature, is_active | Implied: is_system=1 marks the auto-created "Balance Master" group (fees carry-forward) | Feegroup_model, Feegrouptype_model, Feesessiongroup_model, OfflinePayment_model, Studentfee_model (+1) |
| `fee_session_groups` | A fee group activated for a given session (the "fee master") | fee_groups_id, session_id, is_active | FK: fee_groups_id -> fee_groups.id; session_id -> sessions.id | Feesessiongroup_model, Feegrouptype_model, Studentfee_model, Studentfeemaster_model |
| `fee_groups_feetype` | Fee type line inside a session fee group: amount, due date, fine rule | fee_session_group_id, fee_groups_id, feetype_id, session_id, amount, fine_type, due_date, fine_percentage, fine_amount, fine_per_day, is_active | FK: fee_session_group_id -> fee_session_groups.id; fee_groups_id -> fee_groups.id; feetype_id -> feetype.id; session_id -> sessions.id | Feegrouptype_model, Feesessiongroup_model, OfflinePayment_model, Studentfee_model, Studentfeemaster_model |
| `student_fees_master` | Fee group assigned to a student_session | is_system, student_session_id, fee_session_group_id, amount, is_active | FK: fee_session_group_id -> fee_session_groups.id; student_session_id -> student_session.id<br>Implied: fee_session_group_id -> fee_session_groups.id (balance-forward rows too) | Studentfee_model, Feegrouptype_model, Feesessiongroup_model, OfflinePayment_model, Studentfeemaster_model |
| `student_fees_deposite` | Fee payments; one row per student fee line, payments in JSON amount_detail | student_fees_master_id, fee_groups_feetype_id, student_transport_fee_id, amount_detail, is_active | FK: student_transport_fee_id -> student_transport_fees.id; student_fees_master_id -> student_fees_master.id; fee_groups_feetype_id -> fee_groups_feetype.id | Studentfee_model, Feegrouptype_model, Gateway_ins_model, Studentfeemaster_model, Studenttransportfee_model |
| `fees_discounts` | Discount definitions (fixed/percentage) per session | session_id, name, code, type, percentage, amount, discount_limit, expire_date, description, is_active | FK: session_id -> sessions.id | Feediscount_model, StudentAppliedDiscount_model, Studentfeemaster_model |
| `student_fees_discounts` | Discounts allotted to a student_session | student_session_id, fees_discount_id, status, payment_id, description, is_active | FK: fees_discount_id -> fees_discounts.id; student_session_id -> student_session.id | Feediscount_model, StudentAppliedDiscount_model, Studentfeemaster_model |
| `student_applied_discounts` | Discounts applied on a specific fee payment (invoice/sub-invoice) | student_fees_deposite_id, student_fees_discount_id, date, invoice_id, sub_invoice_id | FK: student_fees_deposite_id -> student_fees_deposite.id; student_fees_discount_id -> student_fees_discounts.id<br>Implied: invoice_id/sub_invoice_id -> student_fees_deposite.id / amount_detail key | StudentAppliedDiscount_model, Feediscount_model, Studentfeemaster_model |
| `cumulative_fine` | Tiered fine slabs (overdue days -> fine) for cumulative fine type | overdue_day, fine_amount, fee_groups_feetype_id, fee_session_group_id | Implied: fee_groups_feetype_id -> fee_groups_feetype.id; fee_session_group_id -> fee_session_groups.id | Feegrouptype_model, Feesessiongroup_model, Studentfeemaster_model |
| `fees_reminder` | Automatic before/after due-date reminder rules | reminder_type, day, is_active | - | Feereminder_model |
| `offline_fees_payments` | Bank-transfer payment requests submitted by students/parents | invoice_id, student_session_id, student_fees_master_id, fee_groups_feetype_id, student_transport_fee_id, payment_date, bank_from, bank_account_transferred, reference, amount, submit_date, approve_date, attachment, reply, ... (+2 more) | FK: student_fees_master_id -> student_fees_master.id; fee_groups_feetype_id -> fee_groups_feetype.id; student_transport_fee_id -> student_transport_fees.id; approved_by -> staff.id; student_session_id -> student_session.id<br>Implied: invoice_id = "<student_fees_deposite.id>/<sub_invoice>" once approved | OfflinePayment_model |
| `fee_receipt_no` | Receipt number counter (legacy) | payment | - | Admin_model |
| `feemasters` | LEGACY class-wise fee master (pre fee-groups) | session_id, feetype_id, class_id, amount, description, is_active | FK: session_id -> sessions.id; feetype_id -> feetype.id; class_id -> classes.id<br>Implied: legacy fee model (pre fee-groups) | Feemaster_model, Book_model, Grade_model, Studentfee_model |
| `student_fees` | LEGACY fee payments (pairs with feemasters) | student_session_id, feemaster_id, amount, amount_discount, amount_fine, description, date, payment_mode, is_active | FK: feemaster_id -> feemasters.id; student_session_id -> student_session.id | Studentfee_model, Admin_model |

## Online payments

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `payment_settings` | Payment gateway credentials & mode | payment_type, api_username, api_secret_key, salt, api_publishable_key, api_password, api_signature, api_email, paypal_demo, account_no, is_active, gateway_mode, paytm_website, paytm_industrytype, ... (+2 more) | Implied: payment_type = gateway key; holds gateway secrets in plain text | Paymentsetting_model, Gateway_ins_model |
| `gateway_ins` | Online payment attempt header (gateway, unique txn id, status) | online_admission_id, gateway_name, module_type, unique_id, parameter_details, payment_status | FK: online_admission_id -> online_admissions.id<br>Implied: module_type = fees / online_admission / addon | Gateway_ins_model, Studentfeemaster_model |
| `gateway_ins_response` | Raw callback/response payloads from gateways | gateway_ins_id, posted_data, response | FK: gateway_ins_id -> gateway_ins.id | Gateway_ins_model |
| `student_fees_processing` | Pending online payments awaiting gateway confirmation | gateway_ins_id, fee_category, student_fees_master_id, fee_groups_feetype_id, student_transport_fee_id, amount_detail, is_active | FK: student_fees_master_id -> student_fees_master.id; student_transport_fee_id -> student_transport_fees.id; fee_groups_feetype_id -> fee_groups_feetype.id; gateway_ins_id -> gateway_ins.id | Gateway_ins_model, Studentfeemaster_model |

## Finance (income and expense)

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `income` | Income vouchers (non-fee) | income_head_id, name, invoice_no, date, amount, note, is_active, documents, is_deleted | FK: income_head_id -> income_head.id | Income_model |
| `income_head` | Income heads | income_category, description, is_active, is_deleted | - | Income_model, Incomehead_model, Messages_model |
| `expenses` | Expense vouchers | exp_head_id, name, invoice_no, date, amount, documents, note, is_active, is_deleted | FK: exp_head_id -> expense_head.id | Expense_model, Admin_model, Expensehead_model, Income_model |
| `expense_head` | Expense heads/categories | exp_category, description, is_active, is_deleted | - | Expense_model, Expensehead_model, Income_model, Messages_model |

## Examinations (exam groups)

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `exam_groups` | Exam group (term) with grading system type | name, exam_type, description, is_active | Implied: exam_type = key of config exam_type | Examgroup_model, Batchsubject_model, Examgroupstudent_model, Messages_model |
| `exam_group_class_batch_exams` | An exam inside an exam group, per session | exam, passing_percentage, session_id, date_from, date_to, exam_group_id, use_exam_roll_no, is_publish, is_rank_generated, description, is_active | FK: exam_group_id -> exam_groups.id; session_id -> sessions.id | Examgroup_model, Batchsubject_model, Examgroupstudent_model, Examresult_model, Examstudent_model (+1) |
| `exam_group_class_batch_exam_subjects` | Subjects/papers of an exam with schedule & max/min marks | exam_group_class_batch_exams_id, subject_id, date_from, time_from, duration, room_no, max_marks, min_marks, credit_hours, date_to, is_active | FK: exam_group_class_batch_exams_id -> exam_group_class_batch_exams.id; subject_id -> subjects.id | Examgroup_model, Examsubject_model, Batchsubject_model, Examgroupstudent_model, Examresult_model |
| `exam_group_class_batch_exam_students` | Students enrolled in an exam (+ roll no, rank, remark) | exam_group_class_batch_exam_id, student_id, student_session_id, roll_no, teacher_remark, rank, is_active | FK: exam_group_class_batch_exam_id -> exam_group_class_batch_exams.id; student_id -> students.id; student_session_id -> student_session.id<br>Implied: rank written by rank generation | Examstudent_model, Examgroupstudent_model, Examresult_model |
| `exam_group_students` | Students attached to an exam group | exam_group_id, student_id, student_session_id, is_active | FK: exam_group_id -> exam_groups.id; student_id -> students.id; student_session_id -> student_session.id | Examgroup_model, Examgroupstudent_model, Batchsubject_model |
| `exam_group_exam_results` | Marks per exam-student per exam-subject | exam_group_class_batch_exam_student_id, exam_group_class_batch_exam_subject_id, exam_group_student_id, attendence, get_marks, note, is_active | FK: exam_group_class_batch_exam_subject_id -> exam_group_class_batch_exam_subjects.id; exam_group_student_id -> exam_group_students.id; exam_group_class_batch_exam_student_id -> exam_group_class_batch_exam_students.id | Examgroup_model, Examresult_model, Batchsubject_model, Examgroupstudent_model |
| `exam_group_exam_connections` | Weightage links of exams for consolidated results | exam_group_id, exam_group_class_batch_exams_id, exam_weightage, is_active | FK: exam_group_id -> exam_groups.id; exam_group_class_batch_exams_id -> exam_group_class_batch_exams.id | Examgroup_model |
| `grades` | Grade ranges per grading system (exam_type) | exam_type, name, point, mark_from, mark_upto, description, is_active | Implied: exam_type = key of config exam_type | Grade_model |
| `mark_divisions` | Division (First/Second...) ranges by percentage | name, percentage_from, percentage_to, is_active | - | Marksdivision_model |
| `template_admitcards` | Admit card templates | template, heading, title, left_logo, right_logo, exam_name, school_name, exam_center, sign, background_img, is_name, is_father_name, is_mother_name, is_dob, ... (+9 more) | - | Admitcard_model |
| `template_marksheets` | Marksheet templates | header_image, template, heading, title, left_logo, right_logo, exam_name, school_name, exam_center, left_sign, middle_sign, right_sign, exam_session, is_name, ... (+16 more) | - | Marksheet_model |
| `exams` | LEGACY exam master (pre exam-group module) | name, sesion_id, note, is_active | FK: sesion_id -> sessions.id | Exam_model, Examresult_model, Examschedule_model |
| `exam_schedules` | LEGACY exam timetable (pairs with exams) | session_id, exam_id, teacher_subject_id, date_of_exam, start_to, end_from, room_no, full_marks, passing_marks, note, is_active | FK: session_id -> sessions.id; exam_id -> exams.id | Exam_model, Examschedule_model, Examresult_model, Notification_model, Teachersubject_model |

## Online examination

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `onlineexam` | Online exam / quiz definition | session_id, exam, attempt, exam_from, exam_to, is_quiz, auto_publish_date, time_from, time_to, duration, passing_percentage, description, publish_result, answer_word_count, ... (+7 more) | FK: session_id -> sessions.id | Onlineexam_model, Messages_model, Onlineexamresult_model |
| `questions` | Question bank for online exams | staff_id, subject_id, question_type, level, class_id, section_id, class_section_id, question, opt_a, opt_b, opt_c, opt_d, opt_e, correct, ... (+1 more) | FK: subject_id -> subjects.id; staff_id -> staff.id; class_id -> classes.id; section_id -> sections.id; class_section_id -> class_sections.id | Question_model, Onlineexam_model, Onlineexamquestion_model, Onlineexamresult_model |
| `onlineexam_questions` | Questions attached to an online exam (+ marks, negative marks) | question_id, onlineexam_id, session_id, marks, neg_marks, is_active | FK: onlineexam_id -> onlineexam.id; question_id -> questions.id; session_id -> sessions.id | Onlineexam_model, Onlineexamquestion_model, Onlineexamresult_model |
| `onlineexam_students` | Students assigned to an online exam (+ rank) | onlineexam_id, student_session_id, is_attempted, rank, quiz_attempted | FK: onlineexam_id -> onlineexam.id; student_session_id -> student_session.id | Onlineexam_model, Onlineexamresult_model |
| `onlineexam_attempts` | Each attempt of a student on an online exam | onlineexam_student_id | FK: onlineexam_student_id -> onlineexam_students.id | Onlineexam_model, Onlineexamresult_model |
| `onlineexam_student_results` | Student answer & marks per question | onlineexam_student_id, onlineexam_question_id, select_option, marks, remark, attachment_name, attachment_upload_name | FK: onlineexam_student_id -> onlineexam_students.id; onlineexam_question_id -> onlineexam_questions.id | Onlineexamresult_model |

## Human resource and payroll

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `staff` | Staff master (also admin login: email + hashed password) | employee_id, lang_id, currency_id, department, designation, qualification, work_exp, name, surname, father_name, mother_name, contact_no, emergency_contact_no, email, ... (+34 more) | FK: designation -> staff_designation.id; department -> department.id<br>Implied: lang_id -> languages.id; currency_id -> currencies.id | Staff_model, Admin_model, Apply_leave_model, Audit_model, Bookissue_model (+31) |
| `staff_roles` | Staff -> role assignment (one role per staff in practice) | role_id, staff_id, is_active | FK: role_id -> roles.id; staff_id -> staff.id | Role_model, Staff_model, Staffroles_model, Apply_leave_model, Bookissue_model (+15) |
| `staff_designation` | Staff designations | designation, is_active | - | Designation_model, Staff_model, Generatestaffidcard_model, Messages_model, Payroll_model |
| `department` | HR departments | department_name, is_active | - | Department_model, Generatestaffidcard_model, Payroll_model, Staff_model |
| `staff_attendance` | Daily staff attendance | date, staff_id, staff_attendance_type_id, biometric_attendence, qrcode_attendance, biometric_device_data, user_agent, remark, is_active, in_time, out_time | FK: staff_id -> staff.id; staff_attendance_type_id -> staff_attendance_type.id | Staff_model, Staffattendancemodel, Payroll_model |
| `staff_attendance_type` | Staff attendance codes | type, key_value, is_active, for_qr_attendance, long_lang_name, long_name_style, for_schedule | - | Staffattendancemodel, Attendencetype_model |
| `staff_attendence_schedules` | Per-role entry time windows (QR/biometric attendance) | staff_attendence_type_id, role_id, entry_time_from, entry_time_to, total_institute_hour, is_active | Implied: staff_attendence_type_id -> staff_attendance_type.id; role_id -> roles.id | StaffAttendaceSetting_model |
| `leave_types` | Staff leave types | type, is_active | - | Leavetypes_model, Leaverequest_model, Staff_model |
| `staff_leave_details` | Allotted leaves per staff per leave type | staff_id, leave_type_id, alloted_leave | FK: leave_type_id -> leave_types.id; staff_id -> staff.id | Staff_model, Leaverequest_model |
| `staff_leave_request` | Staff leave applications | staff_id, leave_type_id, leave_from, leave_to, leave_days, employee_remark, admin_remark, approve_date, status, applied_by, document_file, date | FK: staff_id -> staff.id; applied_by -> staff.id; leave_type_id -> leave_types.id | Leaverequest_model, Staff_model, Apply_leave_model |
| `staff_payslip` | Generated payslip per staff per month/year | staff_id, basic, total_allowance, total_deduction, leave_deduction, tax, net_salary, status, month, year, payment_mode, payment_date, remark, generated_by | FK: staff_id -> staff.id<br>Implied: generated_by -> staff.id | Staff_model, Payroll_model, Setting_model |
| `payslip_allowance` | Allowance (positive) / deduction (negative) lines of a payslip | payslip_id, allowance_type, amount, staff_id, cal_type | FK: staff_id -> staff.id; payslip_id -> staff_payslip.id | Payroll_model |
| `staff_payroll` | Pay-scale list (legacy, largely unused) | basic_salary, pay_scale, grade, is_active | Implied: not linked to staff (legacy pay-scale list) | Staff_model |
| `staff_rating` | Ratings of teachers by students/parents | staff_id, comment, rate, user_id, role, status, entrydt | FK: staff_id -> staff.id<br>Implied: user_id -> users.id (student/parent who rated) | Staff_model, Teacher_model |
| `staff_timeline` | Staff timeline entries/documents | staff_id, title, timeline_date, description, document, status, date | FK: staff_id -> staff.id | Timeline_model |

## Library

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `books` | Library book catalogue | book_title, book_no, isbn_no, subject, rack_no, publish, author, qty, perunitcost, postdate, description, available, is_active | - | Book_model, Bookissue_model |
| `libarary_members` | Library membership (students/staff) - note typo in name | library_card_no, member_type, member_id, is_active | Implied: member_id -> students.id (member_type=student) or staff.id (member_type=teacher) | Bookissue_model, Librarymanagement_model, Librarymember_model, Student_model, Teacher_model |
| `book_issues` | Issue/return transactions of books to library members | book_id, member_id, duereturn_date, return_date, issue_date, is_returned, is_active | FK: book_id -> books.id; member_id -> libarary_members.id | Book_model, Bookissue_model, Librarymember_model |

## Inventory

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `item_category` | Inventory item categories | item_category, is_active, description | - | Item_model, Itemcategory_model, Itemissue_model, Itemstock_model |
| `item_store` | Inventory stores | item_store, code, description | - | Item_model, Itemstore_model, Itemstock_model |
| `item_supplier` | Inventory suppliers | item_supplier, phone, email, address, contact_person_name, contact_person_phone, contact_person_email, description | - | Item_model, Itemsupplier_model, Itemstock_model |
| `item` | Inventory item master | item_category_id, item_store_id, item_supplier_id, name, unit, item_photo, description, quantity, date | FK: item_category_id -> item_category.id; item_store_id -> item_store.id; item_supplier_id -> item_supplier.id | Item_model, Itemissue_model, Itemstock_model |
| `item_stock` | Stock-in (purchase) entries | item_id, supplier_id, store_id, symbol, quantity, purchase_price, date, attachment, description, is_active | FK: item_id -> item.id; supplier_id -> item_supplier.id; store_id -> item_store.id | Item_model, Itemstock_model |
| `item_issue` | Items issued to staff (and returns) | issue_type, issue_to, issue_by, issue_date, return_date, item_category_id, item_id, quantity, note, is_returned, is_active | FK: item_id -> item.id; item_category_id -> item_category.id; issue_to -> staff.id; issue_by -> staff.id<br>Implied: issue_type -> roles.id | Item_model, Itemissue_model, Itemstock_model |

## Transport

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `transport_route` | Transport routes | route_title, no_of_vehicle, note, is_active | - | Route_model, Messages_model, OfflinePayment_model, Onlinestudent_model, Pickuppoint_model (+4) |
| `vehicles` | Vehicles with driver details | vehicle_no, vehicle_model, vehicle_photo, manufacture_year, registration_number, chasis_number, max_seating_capacity, driver_name, driver_licence, driver_contact, note | - | Vehicle_model, Onlinestudent_model, Resume_model, Route_model, Student_model (+1) |
| `vehicle_routes` | Vehicle <-> route assignment | route_id, vehicle_id | FK: route_id -> transport_route.id; vehicle_id -> vehicles.id | Route_model, Vehicle_model, Onlinestudent_model, Pickuppoint_model, Resume_model (+2) |
| `pickup_point` | Transport pickup points (with lat/long) | name, latitude, longitude | - | Pickuppoint_model, OfflinePayment_model, Resume_model, Route_model, Routepickuppoint_model (+3) |
| `route_pickup_point` | Pickup points on a route per session, with fee & order | session_id, transport_route_id, pickup_point_id, fees, destination_distance, pickup_time, order_number | FK: transport_route_id -> transport_route.id; pickup_point_id -> pickup_point.id | Pickuppoint_model, Route_model, Routepickuppoint_model, OfflinePayment_model, Resume_model (+5) |
| `transport_feemaster` | Monthly transport fee due dates & fine rules per session | session_id, month, due_date, fine_amount, fine_type, fine_percentage | FK: session_id -> sessions.id | Transportfee_model, OfflinePayment_model, Studentfee_model, Studentfeemaster_model, Studenttransportfee_model |
| `student_transport_fees` | Monthly transport fee lines assigned to a student_session | transport_feemaster_id, student_session_id, route_pickup_point_id, generated_by | FK: student_session_id -> student_session.id; route_pickup_point_id -> route_pickup_point.id; transport_feemaster_id -> transport_feemaster.id<br>Implied: generated_by -> staff.id | Studenttransportfee_model, OfflinePayment_model, Studentfee_model, Studentfeemaster_model |

## Hostel

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `hostel` | Hostels | hostel_name, type, address, intake, description, is_active | - | Hostel_model, Hostelroom_model, Onlinestudent_model, Resume_model, Student_model |
| `room_types` | Hostel room types | room_type, description | - | Roomtype_model, Hostelroom_model, Onlinestudent_model, Resume_model, Student_model |
| `hostel_rooms` | Rooms in a hostel with bed count and cost | hostel_id, room_type_id, room_no, no_of_bed, cost_per_bed, title, description | FK: hostel_id -> hostel.id; room_type_id -> room_types.id | Hostel_model, Hostelroom_model, Onlinestudent_model, Resume_model, Student_model |

## Communication (notices, email, SMS)

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `send_notification` | Notice-board notices | title, publish_date, date, attachment, message, visible_student, visible_staff, visible_parent, created_by, created_id, is_active | FK: created_id -> staff.id | Notification_model |
| `notification_roles` | Roles a notice-board notice is visible to | send_notification_id, role_id, is_active | FK: send_notification_id -> send_notification.id; role_id -> roles.id | Notification_model |
| `read_notification` | Read receipts of notices per user | student_id, parent_id, staff_id, notification_id, is_active | FK: notification_id -> send_notification.id; staff_id -> staff.id; student_id -> students.id<br>Implied: parent_id -> users.id | Notification_model |
| `messages` | Sent/scheduled email/SMS messages (Communicate module) | title, template_id, email_template_id, sms_template_id, send_through, message, send_mail, send_sms, is_group, is_individual, is_class, is_schedule, sent, schedule_date_time, ... (+5 more) | Implied: email_template_id -> email_template.id; sms_template_id -> sms_template.id; group_list/user_list = serialized recipients | Messages_model, Chatuser_model |
| `email_attachments` | Attachments of sent messages | message_id, directory, attachment, attachment_name | FK: message_id -> messages.id | Messages_model |
| `email_template` | Reusable email templates | title, message | - | Messages_model |
| `email_template_attachment` | Attachments bound to email templates | email_template_id, attachment, attachment_name | Implied: email_template_id -> email_template.id | Messages_model |
| `sms_template` | Reusable SMS templates | title, message | - | Messages_model |
| `notification_setting` | Per-event email/SMS/push templates & recipients | type, is_mail, is_sms, is_notification, display_notification, display_sms, is_student_recipient, is_guardian_recipient, is_staff_recipient, display_student_recipient, display_guardian_recipient, display_staff_recipient, subject, template_id, ... (+3 more) | Implied: type = event key (student_admission, fee_submission, ...) read when sending mail/SMS | Notificationsetting_model |
| `email_config` | Outgoing mail engine config (sendmail/SMTP/SES...) | email_type, smtp_server, smtp_port, smtp_email, smtp_username, smtp_password, ssl_tls, smtp_auth, api_key, api_secret, region, is_active | Implied: holds SMTP/API secrets in plain text | Emailconfig_model |
| `sms_config` | SMS gateway credentials | type, name, api_id, authkey, senderid, contact, username, url, password, is_active | Implied: type = SMS gateway key; holds credentials in plain text | Smsconfig_model |

## Download center and content

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `content_types` | Download-center content type lookup (Assignment, Syllabus...) | name, description, is_active | - | Contenttype_model, Uploadcontent_model |
| `upload_contents` | Download-center uploaded files/videos | content_type_id, image, thumb_path, dir_path, real_name, img_name, thumb_name, file_type, mime_type, file_size, vid_url, vid_title, upload_by | FK: upload_by -> staff.id; content_type_id -> content_types.id | Uploadcontent_model, Sharecontent_model |
| `share_contents` | Download-center share (a bundle of uploaded contents) | send_to, title, share_date, valid_upto, description, created_by | FK: created_by -> staff.id | Sharecontent_model |
| `share_content_for` | Recipients of a share (group/student/parent/staff/class-section) | group_id, student_id, user_parent_id, staff_id, class_section_id, share_content_id | FK: share_content_id -> share_contents.id; student_id -> students.id (no action); staff_id -> staff.id (no action); class_section_id -> class_sections.id (no action); user_parent_id -> users.id (no action) | Sharecontent_model |
| `share_upload_contents` | Uploaded files included in a share | upload_content_id, share_content_id | FK: upload_content_id -> upload_contents.id; share_content_id -> share_contents.id | Sharecontent_model |
| `contents` | Legacy download-center content (file assigned to class/role) | title, type, is_public, class_id, cls_sec_id, file, date, note, is_active, created_by | FK: created_by -> staff.id; class_id -> classes.id; cls_sec_id -> class_sections.id | Content_model |
| `content_for` | Legacy: which role/user a content row is shared with | role, content_id, user_id | FK: content_id -> contents.id; user_id -> users.id | Content_model |
| `video_tutorial` | Video tutorials | title, vid_title, description, thumb_path, dir_path, img_name, thumb_name, video_link, created_by | FK: created_by -> staff.id | Video_tutorial_model |
| `video_tutorial_class_sections` | Class-sections a video tutorial is shared with | video_tutorial_id, class_section_id, created_date | FK: class_section_id -> class_sections.id; video_tutorial_id -> video_tutorial.id | Video_tutorial_model |

## Front office

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `enquiry` | Admission enquiries (front office) | name, contact, address, reference, date, description, follow_up_date, note, source, email, assigned, class_id, no_of_child, status, ... (+1 more) | FK: created_by -> staff.id; assigned -> staff.id; class_id -> classes.id<br>Implied: reference/source stored as text (reference/source tables) | Enquiry_model, Admin_model |
| `enquiry_type` | Enquiry type lookup | enquiry_type, description | - | Enquiry_model |
| `follow_up` | Follow-ups on an enquiry | enquiry_id, date, next_date, response, note, followup_by | FK: enquiry_id -> enquiry.id; followup_by -> staff.id | Enquiry_model |
| `reference` | Enquiry reference lookup | reference, description | - | Reference_model, Enquiry_model |
| `source` | Enquiry/complaint source lookup | source, description | - | Source_model, Complaint_Model, Enquiry_model |
| `visitors_book` | Visitor register | staff_id, student_session_id, source, purpose, name, email, contact, id_proof, no_of_people, date, in_time, out_time, note, image, ... (+1 more) | FK: staff_id -> staff.id; student_session_id -> student_session.id<br>Implied: purpose/source stored as text (visitors_purpose/source) | Visitors_model |
| `visitors_purpose` | Visitor purpose lookup | visitors_purpose, description | - | Visitors_model, Visitors_purpose_model |
| `general_calls` | Phone call log (incoming/outgoing) | name, contact, date, description, follow_up_date, call_duration, note, call_type | - | General_call_model |
| `dispatch_receive` | Postal dispatch/receive register (type = dispatch or receive) | reference_no, to_title, type, address, note, from_title, date, image | - | Dispatch_model |
| `complaint` | Front-office complaint register | complaint_type, source, name, contact, email, date, description, action_taken, assigned, note, image | Implied: complaint_type/source stored as text | Complaint_Model |
| `complaint_type` | Complaint type lookup | complaint_type, description | - | Complaint_Model, Enquiry_model |

## Front CMS (public website)

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `front_cms_settings` | Front site theme, logo, social links, analytics | theme, is_active_rtl, is_active_front_cms, is_active_sidebar, logo, contact_us_email, complain_form_email, sidebar_options, whatsapp_url, fb_url, twitter_url, youtube_url, google_plus, instagram_url, ... (+6 more) | - | Frontcms_setting_model |
| `front_cms_menus` | Front site menus | menu, slug, description, open_new_tab, ext_url, ext_url_link, publish, content_type, is_active | - | Cms_menu_model |
| `front_cms_menu_items` | Items of a front site menu (tree) | menu_id, menu, page_id, parent_id, ext_url, open_new_tab, ext_url_link, slug, weight, publish, description, is_active | FK: menu_id -> front_cms_menus.id<br>Implied: page_id -> front_cms_pages.id; parent_id -> front_cms_menu_items.id | Cms_menuitems_model |
| `front_cms_pages` | Front site pages | page_type, is_homepage, title, url, type, slug, meta_title, meta_description, meta_keyword, feature_image, description, publish_date, publish, sidebar, ... (+1 more) | - | Cms_page_model, Cms_menuitems_model |
| `front_cms_page_contents` | Dynamic content blocks attached to a page | page_id, content_type | FK: page_id -> front_cms_pages.id | Cms_page_content_model, Cms_page_model |
| `front_cms_programs` | Front site events/news/gallery posts | type, slug, url, title, date, event_start, event_end, event_venue, description, is_active, meta_title, meta_description, meta_keyword, feature_image, ... (+3 more) | - | Cms_program_model |
| `front_cms_program_photos` | Photos attached to a program/gallery | program_id, media_gallery_id | FK: program_id -> front_cms_programs.id<br>Implied: media_gallery_id -> front_cms_media_gallery.id | Cms_program_model |
| `front_cms_media_gallery` | Front CMS media library | image, thumb_path, dir_path, img_name, thumb_name, file_type, file_size, vid_url, vid_title | - | Cms_media_model, Cms_program_model |

## Calendar and events

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `events` | Calendar events / to-do items | event_title, event_description, start_date, end_date, event_type, event_color, event_for, role_id, is_active | FK: role_id -> roles.id | Calendar_model, Cms_program_model |
| `annual_calendar` | Holiday/vacation/activity entries for the annual calendar | session_id, holiday_type, from_date, to_date, description, is_active, holiday_color, front_site, created_by | FK: session_id -> sessions.id (no action)<br>Implied: holiday_type -> holiday_type.id; created_by -> staff.id | Calendar_model, Holiday_model |
| `holiday_type` | Annual-calendar entry types (Holiday, Vacation, Activity) | type, is_default | - | Holiday_model, Calendar_model |

## Certificates and ID cards

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `certificates` | Certificate templates (student/staff) | certificate_name, certificate_text, left_header, center_header, right_header, left_footer, right_footer, center_footer, background_image, created_for, status, header_height, content_height, footer_height, ... (+3 more) | - | Certificate_model, Generatecertificate_model |
| `id_card` | Student ID card templates | title, school_name, school_address, background, logo, sign_image, enable_vertical_card, header_color, enable_admission_no, enable_student_name, enable_class, enable_fathers_name, enable_mothers_name, enable_address, ... (+7 more) | - | Generateidcard_model, Student_id_card_model |
| `staff_id_card` | Staff ID card templates | title, school_name, school_address, background, logo, sign_image, header_color, enable_vertical_card, enable_staff_role, enable_staff_id, enable_staff_department, enable_designation, enable_name, enable_fathers_name, ... (+7 more) | - | Staffidcard_model, Generatestaffidcard_model |

## Alumni

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `alumni_students` | Post-school contact/occupation details of alumni | student_id, current_email, current_phone, occupation, address, photo | FK: student_id -> students.id | Alumni_model, Student_model |
| `alumni_events` | Events published for alumni (by session/class/sections) | title, event_for, session_id, class_id, section, from_date, to_date, note, photo, is_active, event_notification_message, show_onwebsite | FK: session_id -> sessions.id; class_id -> classes.id<br>Implied: section = JSON list of section ids | Alumni_model |

## Chat

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `chat_users` | Chat participants (wrapper around staff or student) | user_type, staff_id, student_id, create_staff_id, create_student_id, is_active | FK: staff_id -> staff.id; student_id -> students.id; create_staff_id -> staff.id; create_student_id -> students.id | Chatuser_model |
| `chat_connections` | Chat conversation between two chat_users | chat_user_one, chat_user_two, ip, time | FK: chat_user_one -> chat_users.id; chat_user_two -> chat_users.id | Chatuser_model |
| `chat_messages` | Individual chat messages | message, chat_user_id, ip, time, is_first, is_read, chat_connection_id | FK: chat_user_id -> chat_users.id; chat_connection_id -> chat_connections.id | Chatuser_model |

## Settings, security and system

| Table | Purpose | Key columns | Relations | Models |
|---|---|---|---|---|
| `sch_settings` | Single-row global school configuration | base_url, folder_path, name, biometric, biometric_device, email, phone, address, lang_id, languages, dise_code, date_format, time_format, currency, ... (+149 more) | Implied: session_id -> sessions.id (current session); lang_id -> languages.id; currency -> currencies.id; languages = JSON list of languages.id | Setting_model, Currency_model, Language_model, Session_model, Studentsubjectattendence_model |
| `languages` | UI languages (77 seeded) | language, short_code, country_code, is_rtl, is_deleted, is_active | - | Language_model, Setting_model, Staff_model, Studentsubjectattendence_model, User_model |
| `currencies` | Currency list with conversion base_price (multi-currency) | name, short_name, symbol, base_price, is_active | - | Currency_model, Setting_model, Staff_model, User_model |
| `roles` | Staff roles (Admin, Teacher, Accountant, Librarian, Receptionist, Super Admin) | name, slug, is_active, is_system, is_superadmin | Implied: Rbac::hasPrivilege() returns true for role name "Super Admin" (id 7); others checked via roles_permissions | Role_model, Chat_model, Generatestaffidcard_model, Itemissue_model, Leaverequest_model (+11) |
| `roles_permissions` | Role x permission_category grants (can_view/add/edit/delete) | role_id, perm_cat_id, can_view, can_add, can_edit, can_delete | FK: role_id -> roles.id; perm_cat_id -> permission_category.id | Role_model, Rolepermission_model |
| `permission_group` | RBAC module (also module on/off switch) | name, short_code, is_active, system | Implied: short_code + is_active read by Module_lib/Module_model to switch modules on/off | Module_model, Role_model, Sidebarmenu_model, Student_model |
| `permission_category` | RBAC permission (feature) with allowed view/add/edit/delete | perm_group_id, name, short_code, enable_view, enable_add, enable_edit, enable_delete | FK: perm_group_id -> permission_group.id | Role_model, Rolepermission_model |
| `permission_student` | Student/parent-panel module visibility switches | name, short_code, system, student, parent, group_id | FK: group_id -> permission_group.id | Student_model, Module_model |
| `sidebar_menus` | Admin sidebar top-level menu definitions | product_name, permission_group_id, icon, menu, activate_menu, lang_key, system_level, level, sidebar_display, access_permissions, is_active | FK: permission_group_id -> permission_group.id (set null)<br>Implied: access_permissions = RBAC expression on permission_category.short_code | Sidebarmenu_model |
| `sidebar_sub_menus` | Admin sidebar sub-menu definitions with permission expressions | sidebar_menu_id, menu, key, lang_key, url, level, access_permissions, permission_group_id, activate_controller, activate_methods, addon_permission, is_active | FK: sidebar_menu_id -> sidebar_menus.id; permission_group_id -> permission_group.id (set null)<br>Implied: access_permissions = RBAC expression on permission_category.short_code | Sidebarmenu_model |
| `users` | Student and parent logins (plain-text passwords) | user_id, username, password, childs, role, lang_id, currency_id, verification_code, is_active | Implied: user_id -> students.id when role=student (0 for parent); childs = comma list of students.id (parent); lang_id -> languages.id; currency_id -> currencies.id | User_model, Accountant_model, Language_model, Librarian_model, Resume_model (+5) |
| `users_authentication` | API tokens for mobile app (not referenced by web models) | users_id, token, staff_id, expired_at | Implied: users_id -> users.id; staff_id -> staff.id | _none found_ |
| `userlog` | Login history of all users | user, role, class_section_id, ipaddress, user_agent, login_datetime | FK: class_section_id -> class_sections.id<br>Implied: user = username/email of logged-in user | Userlog_model |
| `logs` | Audit trail of insert/update/delete actions | message, record_id, user_id, action, ip_address, platform, agent, time | Implied: user_id -> staff.id | Audit_model |
| `captcha` | Enable/disable captcha per form (login, admission, complain, contact) | name, status | - | Captcha_model |
| `filetypes` | Allowed upload extensions/MIME/sizes | file_extension, file_mime, file_size, image_extension, image_mime, image_size | - | Filetype_model |
| `print_headerfooter` | Header image/footer for printed receipts, payslips, etc. | print_type, header_image, footer_content, created_by, entry_date | Implied: created_by -> staff.id | Setting_model |
| `custom_fields` | Admin-defined extra fields for students/staff | name, belong_to, type, bs_column, validation, field_values, show_table, visible_on_table, weight, is_active | Implied: belong_to = students or staff | Customfield_model, Onlinestudent_model, Staff_model, Student_model |
| `custom_field_values` | Values of custom fields per student/staff record | belong_table_id, custom_field_id, field_value | FK: custom_field_id -> custom_fields.id<br>Implied: belong_table_id -> students.id / staff.id (per custom_fields.belong_to) | Customfield_model, Staff_model, Student_model |
| `addons` | Catalogue of QDOCS paid/free add-ons and their install stage | product_id, image, name, config_name, short_name, directory, description, price, current_version, article_link, installation_by, uninstall_version, unistall_by, addon_prod, ... (+4 more) | - | Addons_model |
| `addon_versions` | Version history/folder paths of installed add-ons | addon_id, version, version_order, folder_path, sort_description | FK: addon_id -> addons.id | Addons_model |
| `migrations` | CodeIgniter migration version (migrations disabled) | version | - | _none found_ |

