# `src/config`: navigation and permission keys

## Files

| File                   | What it holds                                                                                                                                                                                          | Who edits it                                                                                 |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------- |
| `resources.ts`         | **Generated** from `apps/backend/app/core/permissions.py`: module keys, core modules, every permission resource with its allowed actions, the typed `PermissionKey` union and the portal feature keys. | Nobody by hand. Run `npm run sync:permissions` after the backend catalog changes.            |
| `navigation.ts`        | The complete admin sidebar for every module (phase 1 and later phases).                                                                                                                                | Foundation owner. Module agents only flip `status` of their own items (see the root README). |
| `portal-navigation.ts` | Student / parent portal navigation (module + portal feature gated).                                                                                                                                    | Foundation owner.                                                                            |

## Rules

- A permission is `"<resource>:<action>"`. Actions are `view | add | edit | delete`, but **only the actions the backend lists for a resource exist** (e.g. `exam_result:view` exists, `exam_result:add` does not). `PermissionKey` enforces this at compile time, so a typo or a non-existent action fails `npm run typecheck`.
- Superadmin (`me.role.is_superadmin`) passes every check.
- A nav item is shown when the user has **any** of its permissions, its module (item override, else group module) is enabled in settings, and (for attendance items) the school's `attendance_mode` matches.
- `status: "planned"` items show a _Soon_ badge and render the generic placeholder at `src/app/(admin)/admin/[...slug]/page.tsx`. A real route always takes precedence over the catch-all.
- Labels: `nav.groups.<group key>` and `nav.items.<item key>` in `src/messages/en.json`.
- The backend catalog is the source of truth. If you need a key that does not exist, request it from the foundation owner (backend `permissions.py`), then re-run the sync script.

## Module keys

`system_settings`, `student_information`, `academics`, `multi_class`, `online_admission`, `student_attendance`, `examination`, `fees_collection`, `income`, `expense`, `human_resource`, `communicate`, `dashboard_and_widgets`, `reports`, `download_center`, `library`, `inventory`, `transport`, `hostel`, `front_cms`, `front_office`, `homework`, `lesson_plan`, `online_examination`, `certificate`, `calendar_to_do_list`, `annual_calendar`, `alumni`, `chat`, `student_cv`

Core (cannot be disabled): `system_settings`, `student_information`, `academics`, `human_resource`, `dashboard_and_widgets`, `reports`.

## Navigation: every item and its permission key

### Front Office (`front_office`, module `front_office`)

| Item key              | Route                                 | Permission (any of)       | Module override | Status  |
| --------------------- | ------------------------------------- | ------------------------- | --------------- | ------- |
| `admission_enquiries` | `/admin/front-office/enquiries`       | `admission_enquiry:view`  |                 | planned |
| `visitors`            | `/admin/front-office/visitors`        | `visitor_book:view`       |                 | planned |
| `phone_call_logs`     | `/admin/front-office/phone-calls`     | `phone_call_log:view`     |                 | planned |
| `postal_dispatch`     | `/admin/front-office/postal-dispatch` | `postal_dispatch:view`    |                 | planned |
| `postal_receive`      | `/admin/front-office/postal-receive`  | `postal_receive:view`     |                 | planned |
| `complaints`          | `/admin/front-office/complaints`      | `complaint:view`          |                 | planned |
| `front_office_setup`  | `/admin/front-office/setup`           | `front_office_setup:view` |                 | planned |

### Student Information (`student_information`, module `student_information`)

| Item key               | Route                             | Permission (any of)        | Module override    | Status  |
| ---------------------- | --------------------------------- | -------------------------- | ------------------ | ------- |
| `student_details`      | `/admin/students`                 | `student:view`             |                    | planned |
| `student_admission`    | `/admin/students/new`             | `student:add`              |                    | planned |
| `student_import`       | `/admin/students/import`          | `student_import:view`      |                    | planned |
| `online_admissions`    | `/admin/admissions`               | `online_admission:view`    | `online_admission` | planned |
| `disabled_students`    | `/admin/students/disabled`        | `disable_student:view`     |                    | planned |
| `multi_class_students` | `/admin/students/multi-class`     | `multi_class_student:view` | `multi_class`      | planned |
| `bulk_delete_students` | `/admin/students/bulk-delete`     | `student:delete`           |                    | planned |
| `student_categories`   | `/admin/students/categories`      | `student_category:view`    |                    | planned |
| `student_houses`       | `/admin/students/houses`          | `student_house:view`       |                    | planned |
| `disable_reasons`      | `/admin/students/disable-reasons` | `disable_reason:view`      |                    | planned |
| `student_cv_build`     | `/admin/students/cv`              | `cv_build:view`            | `student_cv`       | planned |
| `student_cv_download`  | `/admin/students/cv/download`     | `cv_download:view`         | `student_cv`       | planned |

### Fees Collection (`fees_collection`, module `fees_collection`)

| Item key              | Route                       | Permission (any of)        | Module override | Status  |
| --------------------- | --------------------------- | -------------------------- | --------------- | ------- |
| `collect_fees`        | `/admin/fees/collect`       | `collect_fees:view`        |                 | planned |
| `search_fee_payments` | `/admin/fees/payments`      | `search_fees_payment:view` |                 | planned |
| `search_due_fees`     | `/admin/fees/due`           | `search_due_fees:view`     |                 | planned |
| `fee_structures`      | `/admin/fees/masters`       | `fees_master:view`         |                 | planned |
| `fee_groups`          | `/admin/fees/groups`        | `fees_group:view`          |                 | planned |
| `fee_types`           | `/admin/fees/types`         | `fees_type:view`           |                 | planned |
| `fee_discounts`       | `/admin/fees/discounts`     | `fees_discount:view`       |                 | planned |
| `fee_carry_forward`   | `/admin/fees/carry-forward` | `fees_carry_forward:view`  |                 | planned |
| `fee_reminders`       | `/admin/fees/reminders`     | `fees_reminder:view`       |                 | planned |

### Online Payments (`online_payments`, module `fees_collection`)

| Item key           | Route                     | Permission (any of)         | Module override | Status  |
| ------------------ | ------------------------- | --------------------------- | --------------- | ------- |
| `offline_payments` | `/admin/payments/offline` | `offline_bank_payment:view` |                 | planned |
| `online_payments`  | `/admin/payments/online`  | `search_fees_payment:view`  |                 | planned |

### Income (`income`, module `income`)

| Item key        | Route                  | Permission (any of)  | Module override | Status  |
| --------------- | ---------------------- | -------------------- | --------------- | ------- |
| `income_add`    | `/admin/income`        | `income:view`        |                 | planned |
| `income_search` | `/admin/income/search` | `search_income:view` |                 | planned |
| `income_heads`  | `/admin/income/heads`  | `income_head:view`   |                 | planned |

### Expense (`expense`, module `expense`)

| Item key         | Route                    | Permission (any of)   | Module override | Status  |
| ---------------- | ------------------------ | --------------------- | --------------- | ------- |
| `expense_add`    | `/admin/expenses`        | `expense:view`        |                 | planned |
| `expense_search` | `/admin/expenses/search` | `search_expense:view` |                 | planned |
| `expense_heads`  | `/admin/expenses/heads`  | `expense_head:view`   |                 | planned |

### Attendance (`attendance`, module `student_attendance`)

| Item key                    | Route                              | Permission (any of)       | Module override      | Status  |
| --------------------------- | ---------------------------------- | ------------------------- | -------------------- | ------- |
| `student_attendance`        | `/admin/attendance`                | `student_attendance:view` | (attendance: daily)  | planned |
| `attendance_by_date`        | `/admin/attendance/by-date`        | `attendance_by_date:view` | (attendance: daily)  | planned |
| `period_attendance`         | `/admin/attendance/period`         | `student_attendance:view` | (attendance: period) | planned |
| `period_attendance_by_date` | `/admin/attendance/period/by-date` | `attendance_by_date:view` | (attendance: period) | planned |
| `student_leave`             | `/admin/attendance/leave`          | `student_leave:view`      |                      | planned |

### Examinations (`examinations`, module `examination`)

| Item key            | Route                            | Permission (any of)      | Module override | Status  |
| ------------------- | -------------------------------- | ------------------------ | --------------- | ------- |
| `exam_groups`       | `/admin/exams/groups`            | `exam_group:view`        |                 | planned |
| `exam_schedule`     | `/admin/exams/schedule`          | `exam_schedule:view`     |                 | planned |
| `exam_results`      | `/admin/exams/results`           | `exam_result:view`       |                 | planned |
| `admit_card_design` | `/admin/exams/admit-cards`       | `design_admit_card:view` |                 | planned |
| `admit_card_print`  | `/admin/exams/admit-cards/print` | `print_admit_card:view`  |                 | planned |
| `marksheet_design`  | `/admin/exams/marksheets`        | `design_marksheet:view`  |                 | planned |
| `marksheet_print`   | `/admin/exams/marksheets/print`  | `print_marksheet:view`   |                 | planned |
| `grades`            | `/admin/exams/grades`            | `marks_grade:view`       |                 | planned |
| `marks_divisions`   | `/admin/exams/marks-divisions`   | `marks_division:view`    |                 | planned |

### Online Exams (`online_examinations`, module `online_examination`)

| Item key        | Route                           | Permission (any of)  | Module override | Status  |
| --------------- | ------------------------------- | -------------------- | --------------- | ------- |
| `online_exams`  | `/admin/online-exams`           | `online_exam:view`   |                 | planned |
| `question_bank` | `/admin/online-exams/questions` | `question_bank:view` |                 | planned |

### Lesson Plan (`lesson_plan`, module `lesson_plan`)

| Item key                 | Route                                | Permission (any of)    | Module override | Status  |
| ------------------------ | ------------------------------------ | ---------------------- | --------------- | ------- |
| `copy_old_lessons`       | `/admin/lesson-plan/copy`            | `copy_old_lesson:view` |                 | planned |
| `manage_lesson_plan`     | `/admin/lesson-plan`                 | `lesson_plan:view`     |                 | planned |
| `manage_syllabus_status` | `/admin/lesson-plan/syllabus-status` | `syllabus_status:view` |                 | planned |
| `lessons`                | `/admin/lesson-plan/lessons`         | `lesson:view`          |                 | planned |
| `topics`                 | `/admin/lesson-plan/topics`          | `topic:view`           |                 | planned |

### Academics (`academics`, module `academics`)

| Item key            | Route                                | Permission (any of)      | Module override   | Status  |
| ------------------- | ------------------------------------ | ------------------------ | ----------------- | ------- |
| `class_timetable`   | `/admin/academics/timetable`         | `class_timetable:view`   |                   | planned |
| `teacher_timetable` | `/admin/academics/teacher-timetable` | `teacher_timetable:view` |                   | planned |
| `class_teachers`    | `/admin/academics/class-teachers`    | `class_teacher:view`     |                   | planned |
| `promote_students`  | `/admin/academics/promote`           | `promote_student:view`   |                   | planned |
| `subject_groups`    | `/admin/academics/subject-groups`    | `subject_group:view`     |                   | planned |
| `subjects`          | `/admin/academics/subjects`          | `subject:view`           |                   | planned |
| `classes`           | `/admin/academics/classes`           | `class:view`             |                   | planned |
| `sections`          | `/admin/academics/sections`          | `section:view`           |                   | planned |
| `annual_calendar`   | `/admin/academics/annual-calendar`   | `annual_calendar:view`   | `annual_calendar` | planned |
| `holiday_types`     | `/admin/academics/holiday-types`     | `holiday_type:view`      | `annual_calendar` | planned |

### Human Resource (`human_resource`, module `human_resource`)

| Item key                 | Route                       | Permission (any of)         | Module override | Status  |
| ------------------------ | --------------------------- | --------------------------- | --------------- | ------- |
| `staff_directory`        | `/admin/hr/staff`           | `staff:view`                |                 | planned |
| `staff_attendance`       | `/admin/hr/attendance`      | `staff_attendance:view`     |                 | planned |
| `payroll`                | `/admin/hr/payroll`         | `staff_payroll:view`        |                 | planned |
| `approve_leave_requests` | `/admin/hr/leave-requests`  | `staff_leave_approval:view` |                 | planned |
| `apply_leave`            | `/admin/hr/my-leave`        | `staff_leave_request:view`  |                 | planned |
| `leave_types`            | `/admin/hr/leave-types`     | `leave_type:view`           |                 | planned |
| `teacher_ratings`        | `/admin/hr/teacher-ratings` | `teacher_rating:view`       |                 | planned |
| `departments`            | `/admin/hr/departments`     | `department:view`           |                 | planned |
| `designations`           | `/admin/hr/designations`    | `designation:view`          |                 | planned |
| `disabled_staff`         | `/admin/hr/staff/disabled`  | `disable_staff:view`        |                 | planned |

### Communicate (`communicate`, module `communicate`)

| Item key                 | Route                                  | Permission (any of)           | Module override       | Status  |
| ------------------------ | -------------------------------------- | ----------------------------- | --------------------- | ------- |
| `notice_board`           | `/admin/communicate/notices`           | `notice_board:view`           |                       | planned |
| `send_email`             | `/admin/communicate/email`             | `email:view`                  |                       | planned |
| `send_sms`               | `/admin/communicate/sms`               | `sms:view`                    |                       | planned |
| `email_sms_log`          | `/admin/communicate/log`               | `email_sms_log:view`          |                       | planned |
| `scheduled_messages`     | `/admin/communicate/scheduled`         | `schedule_email_sms_log:view` |                       | planned |
| `login_credentials_send` | `/admin/communicate/login-credentials` | `login_credentials_send:view` |                       | planned |
| `email_templates`        | `/admin/communicate/email-templates`   | `email_template:view`         |                       | planned |
| `sms_templates`          | `/admin/communicate/sms-templates`     | `sms_template:view`           |                       | planned |
| `calendar`               | `/admin/calendar`                      | `calendar_todo:view`          | `calendar_to_do_list` | planned |
| `chat`                   | `/admin/chat`                          | `chat:view`                   | `chat`                | planned |

### Download Center (`download_center`, module `download_center`)

| Item key             | Route                            | Permission (any of)   | Module override | Status  |
| -------------------- | -------------------------------- | --------------------- | --------------- | ------- |
| `upload_content`     | `/admin/downloads/content`       | `content:view`        |                 | planned |
| `content_share_list` | `/admin/downloads/shared`        | `content_share:view`  |                 | planned |
| `content_types`      | `/admin/downloads/content-types` | `content_type:view`   |                 | planned |
| `video_tutorials`    | `/admin/downloads/videos`        | `video_tutorial:view` |                 | planned |

### Homework (`homework`, module `homework`)

| Item key            | Route                               | Permission (any of)     | Module override | Status  |
| ------------------- | ----------------------------------- | ----------------------- | --------------- | ------- |
| `homework`          | `/admin/homework`                   | `homework:view`         |                 | planned |
| `daily_assignments` | `/admin/homework/daily-assignments` | `daily_assignment:view` |                 | planned |

### Library (`library`, module `library`)

| Item key                  | Route                             | Permission (any of)           | Module override | Status  |
| ------------------------- | --------------------------------- | ----------------------------- | --------------- | ------- |
| `books`                   | `/admin/library/books`            | `book:view`                   |                 | planned |
| `book_issue_return`       | `/admin/library/issue-return`     | `book_issue_return:view`      |                 | planned |
| `library_student_members` | `/admin/library/members/students` | `library_member_student:view` |                 | planned |
| `library_staff_members`   | `/admin/library/members/staff`    | `library_member_staff:view`   |                 | planned |

### Inventory (`inventory`, module `inventory`)

| Item key          | Route                         | Permission (any of)  | Module override | Status  |
| ----------------- | ----------------------------- | -------------------- | --------------- | ------- |
| `issue_items`     | `/admin/inventory/issues`     | `issue_item:view`    |                 | planned |
| `item_stock`      | `/admin/inventory/stock`      | `item_stock:view`    |                 | planned |
| `items`           | `/admin/inventory/items`      | `item:view`          |                 | planned |
| `item_categories` | `/admin/inventory/categories` | `item_category:view` |                 | planned |
| `item_stores`     | `/admin/inventory/stores`     | `item_store:view`    |                 | planned |
| `item_suppliers`  | `/admin/inventory/suppliers`  | `item_supplier:view` |                 | planned |

### Transport (`transport`, module `transport`)

| Item key                 | Route                                  | Permission (any of)           | Module override | Status  |
| ------------------------ | -------------------------------------- | ----------------------------- | --------------- | ------- |
| `transport_fees_master`  | `/admin/transport/fees`                | `transport_fees_master:view`  |                 | planned |
| `pickup_points`          | `/admin/transport/pickup-points`       | `pickup_point:view`           |                 | planned |
| `transport_routes`       | `/admin/transport/routes`              | `route:view`                  |                 | planned |
| `vehicles`               | `/admin/transport/vehicles`            | `vehicle:view`                |                 | planned |
| `route_vehicles`         | `/admin/transport/route-vehicles`      | `assign_vehicle:view`         |                 | planned |
| `route_pickup_points`    | `/admin/transport/route-pickup-points` | `route_pickup_point:view`     |                 | planned |
| `student_transport_fees` | `/admin/transport/student-fees`        | `student_transport_fees:view` |                 | planned |

### Hostel (`hostel`, module `hostel`)

| Item key       | Route                      | Permission (any of) | Module override | Status  |
| -------------- | -------------------------- | ------------------- | --------------- | ------- |
| `hostel_rooms` | `/admin/hostel/rooms`      | `hostel_room:view`  |                 | planned |
| `room_types`   | `/admin/hostel/room-types` | `room_type:view`    |                 | planned |
| `hostels`      | `/admin/hostel`            | `hostel:view`       |                 | planned |

### Certificate (`certificate`, module `certificate`)

| Item key                   | Route                               | Permission (any of)           | Module override | Status  |
| -------------------------- | ----------------------------------- | ----------------------------- | --------------- | ------- |
| `student_certificates`     | `/admin/certificates`               | `student_certificate:view`    |                 | planned |
| `generate_certificate`     | `/admin/certificates/generate`      | `generate_certificate:view`   |                 | planned |
| `student_id_cards`         | `/admin/id-cards/students`          | `student_id_card:view`        |                 | planned |
| `generate_student_id_card` | `/admin/id-cards/students/generate` | `generate_id_card:view`       |                 | planned |
| `staff_id_cards`           | `/admin/id-cards/staff`             | `staff_id_card:view`          |                 | planned |
| `generate_staff_id_card`   | `/admin/id-cards/staff/generate`    | `generate_staff_id_card:view` |                 | planned |

### Front CMS (`front_cms`, module `front_cms`)

| Item key      | Route                | Permission (any of) | Module override | Status  |
| ------------- | -------------------- | ------------------- | --------------- | ------- |
| `cms_events`  | `/admin/cms/events`  | `cms_event:view`    |                 | planned |
| `cms_gallery` | `/admin/cms/gallery` | `cms_gallery:view`  |                 | planned |
| `cms_news`    | `/admin/cms/news`    | `cms_news:view`     |                 | planned |
| `cms_media`   | `/admin/cms/media`   | `cms_media:view`    |                 | planned |
| `cms_pages`   | `/admin/cms/pages`   | `cms_page:view`     |                 | planned |
| `cms_menus`   | `/admin/cms/menus`   | `cms_menu:view`     |                 | planned |
| `cms_banners` | `/admin/cms/banners` | `cms_banner:view`   |                 | planned |

### Alumni (`alumni`, module `alumni`)

| Item key        | Route                  | Permission (any of) | Module override | Status  |
| --------------- | ---------------------- | ------------------- | --------------- | ------- |
| `manage_alumni` | `/admin/alumni`        | `alumni:view`       |                 | planned |
| `alumni_events` | `/admin/alumni/events` | `alumni_event:view` |                 | planned |

### Reports (`reports`, module `reports`)

| Item key                     | Route                         | Permission (any of)                                                                                                                                                                                                                                                                                                                                        | Module override      | Status  |
| ---------------------------- | ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------- | ------- |
| `report_student_information` | `/admin/reports/students`     | `student_report:view`, `guardian_report:view`, `student_history:view`, `student_login_credential_report:view`, `class_subject_report:view`, `admission_report:view`, `sibling_report:view`, `student_profile:view`, `student_gender_ratio_report:view`, `student_teacher_ratio_report:view`, `online_admission_report:view`                                |                      | planned |
| `report_finance`             | `/admin/reports/finance`      | `fees_statement:view`, `balance_fees_report:view`, `balance_fees_report_with_remark:view`, `balance_fees_statement:view`, `fees_collection_report:view`, `online_fees_collection_report:view`, `daily_collection_report:view`, `income_report:view`, `income_group_report:view`, `expense_report:view`, `expense_group_report:view`, `payroll_report:view` |                      | planned |
| `report_attendance`          | `/admin/reports/attendance`   | `attendance_report:view`, `student_attendance_type_report:view`, `student_period_attendance_report:view`, `daily_attendance_report:view`, `biometric_attendance_log:view`, `staff_attendance_report:view`                                                                                                                                                  | `student_attendance` | planned |
| `report_examinations`        | `/admin/reports/exams`        | `exam_marks_report:view`, `rank_report:view`                                                                                                                                                                                                                                                                                                               | `examination`        | planned |
| `report_online_examinations` | `/admin/reports/online-exams` | `online_exam_wise_report:view`, `online_exams_report:view`, `online_exams_attempt_report:view`, `online_exams_rank_report:view`                                                                                                                                                                                                                            | `online_examination` | planned |
| `report_lesson_plan`         | `/admin/reports/lesson-plan`  | `syllabus_status_report:view`, `teacher_syllabus_status_report:view`                                                                                                                                                                                                                                                                                       | `lesson_plan`        | planned |
| `report_human_resource`      | `/admin/reports/hr`           | `staff_report:view`, `payroll_report:view`                                                                                                                                                                                                                                                                                                                 |                      | planned |
| `report_homework`            | `/admin/reports/homework`     | `homework_evaluation_report:view`                                                                                                                                                                                                                                                                                                                          | `homework`           | planned |
| `report_library`             | `/admin/reports/library`      | `book_issue_report:view`, `book_due_report:view`, `book_inventory_report:view`, `book_issue_return_report:view`                                                                                                                                                                                                                                            | `library`            | planned |
| `report_inventory`           | `/admin/reports/inventory`    | `stock_report:view`, `add_item_report:view`, `issue_item_report:view`                                                                                                                                                                                                                                                                                      | `inventory`          | planned |
| `report_transport`           | `/admin/reports/transport`    | `transport_report:view`                                                                                                                                                                                                                                                                                                                                    | `transport`          | planned |
| `report_hostel`              | `/admin/reports/hostel`       | `hostel_report:view`                                                                                                                                                                                                                                                                                                                                       | `hostel`             | planned |
| `report_alumni`              | `/admin/reports/alumni`       | `alumni_report:view`                                                                                                                                                                                                                                                                                                                                       | `alumni`             | planned |
| `report_user_log`            | `/admin/reports/user-log`     | `user_log:view`                                                                                                                                                                                                                                                                                                                                            |                      | planned |

### System Settings (`system_settings`, module `null`)

| Item key                    | Route                              | Permission (any of)           | Module override    | Status  |
| --------------------------- | ---------------------------------- | ----------------------------- | ------------------ | ------- |
| `general_settings`          | `/admin/settings`                  | `general_setting:view`        |                    | ready   |
| `modules`                   | `/admin/settings/modules`          | `module_setting:view`         |                    | ready   |
| `academic_years`            | `/admin/settings/academic-years`   | `academic_year:view`          |                    | ready   |
| `roles_permissions`         | `/admin/settings/roles`            | `role:view`                   |                    | ready   |
| `users`                     | `/admin/settings/users`            | `user_account:view`           |                    | ready   |
| `audit_logs`                | `/admin/settings/audit-logs`       | `audit_log:view`              |                    | ready   |
| `notification_settings`     | `/admin/settings/notifications`    | `notification_setting:view`   |                    | planned |
| `sms_settings`              | `/admin/settings/sms`              | `sms_setting:view`            |                    | planned |
| `email_settings`            | `/admin/settings/email`            | `email_setting:view`          |                    | planned |
| `payment_methods`           | `/admin/settings/payment-methods`  | `payment_method:view`         |                    | planned |
| `print_header_footer`       | `/admin/settings/print-templates`  | `print_header_footer:view`    |                    | planned |
| `front_cms_settings`        | `/admin/settings/front-cms`        | `front_cms_setting:view`      | `front_cms`        | planned |
| `online_admission_settings` | `/admin/settings/online-admission` | `online_admission:edit`       | `online_admission` | planned |
| `student_profile_update`    | `/admin/settings/student-profile`  | `student_profile_update:view` |                    | planned |
| `languages`                 | `/admin/settings/languages`        | `language:view`               |                    | planned |
| `currencies`                | `/admin/settings/currencies`       | `currency:view`               |                    | planned |
| `custom_fields`             | `/admin/settings/custom-fields`    | `custom_field:view`           |                    | planned |
| `system_fields`             | `/admin/settings/system-fields`    | `system_field:view`           |                    | planned |
| `file_types`                | `/admin/settings/files`            | `file:view`                   |                    | planned |
| `backup_restore`            | `/admin/settings/backups`          | `backup:view`                 |                    | planned |
