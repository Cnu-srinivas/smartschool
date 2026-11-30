# 44 — Calendar & To-do, Annual Calendar (Holidays), Chat, Notice Board / Notifications, Audit Trail & User Log

> Scope: Smart School (QDOCS) on CodeIgniter 3.1.13. All paths are relative to `application/`.
> Schema source: `controllers/install/database.sql` (the only `*.sql` file in the tree).
> Audience: developers and functional consultants. Statements marked **(unverified)** are inferred and were not traced end to end.

---

## 0. Summary of cross-cutting findings

| # | Area | Finding | Severity |
|---|------|---------|----------|
| 1 | Chat | No participant check on `chat_connection_id`. Any logged-in staff member, student or parent can read, and post into, any conversation. `getChatRecord`, `chatUpdate` and `newMessage` in both `admin/Chat` and `user/Chat` are affected. | High (IDOR) |
| 2 | Chat | Raw SQL concatenation of `keyword`, `chat_connection_id`, `last_chat_id` and `users[]` in `Chatuser_model`. | High (SQLi) |
| 3 | Chat | Messages are echoed without HTML escaping. `xss_clean` on input is the only defence. | Medium (stored XSS) |
| 4 | Audit / User log | `admin/Audit` and `admin/Userlog` do not check permissions. Their `delete()` methods **TRUNCATE** the whole `logs` or `userlog` table for any logged-in staff member. | High |
| 5 | Calendar | `user/Calendar::delete_event`, `markcomplete` and `gettaskbyid`, and admin `saveevent` and `markcomplete`, do not check ownership or permission. A student can delete any event, including public or admin events. | High (IDOR) |
| 6 | Notifications | `Notification_model::get()` builds SQL from the `message_id` POST value without escaping. `updateStatusforStaff` checks `parent_id` instead of `staff_id`. The parent unread query ignores the parent. | Medium |
| 7 | Holidays | `Holiday::add`, `holidaytype`, `add_holiday_type`, `editholidaytype` and `delete_holiday_type` (a GET request) do not check permissions. Attendance **does not use** `annual_calendar`. | Medium |
| 8 | Chat polling | Each open chat window polls every **2 s**, plus every 15 s and 25 s. An interval-handle bug leaks the timers. | Performance |

---

## 1. Calendar & To-do list

### 1.1 Purpose
This is a personal and shared event calendar built on FullCalendar, with a simple To-do list. Staff use it on the admin panel and on the dashboard widget. Students and parents use it on the user panel. Holidays from the Annual Calendar (section 2) are merged into the calendar feed.

### 1.2 Data model — table `events`
| Column | Meaning |
|---|---|
| `event_title`, `event_description` | Text. The description is empty for tasks. |
| `start_date`, `end_date` | Datetime. For tasks, both hold the task date at 00:00:00. |
| `event_type` | `public`, `private`, `sameforall`, `protected` or `task`. |
| `event_color` | Hex colour. The palette is hard-coded in `controllers/admin/Calendar.php:23`. The default is `#337ab7`, and tasks use `#000`. |
| `event_for` | Varchar. It holds a user id for `private`/`task`, a role id for `sameforall`/`protected`, and `"0"` for `public`. |
| `role_id` | Set only for **staff tasks**. It is NULL for student tasks. |
| `is_active` | Task completion flag, `"no"` or `"yes"`. The value is posted by the UI. |

Holidays come from `annual_calendar` joined to `holiday_type` through a `UNION ALL` in `Calendar_model::getEvents()` (`models/Calendar_model.php:32-39`) and `getStudentEvents()` (`:41-48`). The student feed includes only holidays with `front_site=1`.

### 1.3 Visibility rules (as implemented)
| event_type | Who sees it (admin feed `admin/calendar/getevents`, `controllers/admin/Calendar.php:230-314`) | Student/parent feed (`user/calendar/getevents`) |
|---|---|---|
| `public` | All staff (`event_for == "0"`) | Everyone |
| `private` | The creating staff member only (`event_for == staff id`) | Hidden |
| `sameforall` ("All <role>") | Staff whose role id equals `event_for` | Hidden |
| `protected` | **All staff.** The `elseif ($event_type=='protected')` branch at `:277` adds it without any condition, so "protected" really means "all staff". | Hidden |
| `task` | Owner only (`event_for == id` **and** `role_id` match) | Owner only (`event_for == session id`). **No role check**, see quirks. |
| holiday (annual_calendar) | All staff (all holiday types, all sessions, **not filtered by session**) | Only `front_site=1` |

### 1.4 URL table
| Controller/method | Purpose | Permission key |
|---|---|---|
| `admin/calendar/events` | Calendar page plus a paginated to-do list (10 per page) | `calendar_to_do_list` can_view |
| `admin/calendar/getevents` | JSON event feed for FullCalendar. Used by `views/layout/footer.php:269` on the dashboard. | **none** |
| `admin/calendar/saveevent` | Create an event | **none** (add check missing) |
| `admin/calendar/updateevent` | Update an event | can_edit |
| `admin/calendar/view_event/{id}` | Event JSON | can_view (no ownership check) |
| `admin/calendar/delete_event/{id}` | Delete an event | can_delete (no ownership check) |
| `admin/calendar/addtodo` | Create or update a task (POST `eventid` updates) | can_add |
| `admin/calendar/gettaskbyid/{id}` | Task JSON | can_edit |
| `admin/calendar/markcomplete/{id}` | Set `is_active` | **none** |
| `user/calendar/index` | Student/parent calendar page and to-do list | none (Student_Controller login only) |
| `user/calendar/getevents` | Student feed | none |
| `user/calendar/addtodo`, `gettaskbyid/{id}`, `markcomplete/{id}`, `delete_event/{id}` | Student to-do CRUD | none, and **no ownership check** |

The dashboard view renders the widget only when `module_lib->hasActive('calendar_to_do_list')` and the user has `can_view` (`views/admin/dashboard.php:527-528`).

### 1.5 Controller → model → table
| Controller | Model | Tables |
|---|---|---|
| `admin/Calendar`, `user/Calendar` | `calendar_model`, autoloaded in `core/MY_Controller.php:19` | `events`, `annual_calendar`, `holiday_type` |
| `layout/header.php:200,213` and `layout/student/header.php:186,199` (task bell) | `Customlib::countincompleteTask/getincompleteTask` → `calendar_model` | `events` (tasks due **today** with `is_active='no'`) |
| `Cron` (`controllers/Cron.php:285-315`) | `calendar_model::geteventreminder`, `staff_model` | `events`, `staff`, `students` |

### 1.6 Business rules and notifications
- A task is a single-day item. `end_date = start_date` (`controllers/admin/Calendar.php:81-104`).
- The header "today's tasks" badge matches `start_date = CURDATE()`. This works only because tasks are stored at midnight (`models/Calendar_model.php:74-84`).
- **Event e-mail reminder (cron).** When `event_reminder` is enabled, `Cron` selects events whose start date is `today + calendar_event_reminder` days. It e-mails recipients as follows:
  - `private`: the owner staff member.
  - `sameforall`: all active staff in the role.
  - `public`: every active staff member plus every active student in the current session (`Calendar_model::getstaffandstudentemail`).
  - The mapping for `protected` and `task` was not traced **(unverified)**.
- No SMS or push is sent for calendar events.

### 1.7 Quirks and bugs
1. **Student can delete any event.** `controllers/user/Calendar.php:193-202` calls `deleteEvent($id)` with no ownership check. Students and parents can remove admin `public` events or other users' tasks by id. The same applies to `markcomplete` (`:180-191`) and `gettaskbyid` (`:174-178`, which leaks any event's content).
2. **Admin IDOR.** `admin/calendar/addtodo` with a posted `eventid` updates any event row and rewrites it as a task owned by the caller (`controllers/admin/Calendar.php:82-94`). `delete_event` and `view_event` also skip the ownership check. `saveevent` (`:116`) has no `can_add` check.
3. **Student task id collision (unverified).** Student tasks store `event_for = users.id` with `role_id NULL`. The student feed (`controllers/user/Calendar.php:66-72`) matches on `event_for` only, and `getStudentEvents` returns *all* `task` rows. As a result, a staff task whose `staff.id` equals the student's `users.id` could appear in the student's calendar.
4. The admin to-do count uses `countrows($id, 0)` while the listing uses `getTask($id, null)` (`controllers/user/Calendar.php:25,46`). `role_id = 0` and `role_id IS NULL` differ, so pagination totals are wrong for student tasks.
5. The admin holiday merge ignores `session_id`. Holidays from past sessions stay on the staff calendar (`models/Calendar_model.php:32-39`).
6. In the `getevents` loop, `$eventdata` is never initialised. If rows exist but none match, the response is `null` and a PHP notice is raised (`controllers/admin/Calendar.php:312`).
7. `event_title` is echoed raw in the to-do list (`views/setting/eventcalendar.php:48`). Input `xss_clean` is the only protection.

---

## 2. Annual Calendar / Holidays

### 2.1 Purpose
The Annual Calendar maintains the school's list of **Holidays, Vacations and Activities** for the current session. Entries can be published on the public front site at `/annual_calendar`, and they are merged into the calendar feeds.

### 2.2 Tables
| Table | Key columns |
|---|---|
| `annual_calendar` | `session_id` (FK `sessions`), `holiday_type` (FK-like to `holiday_type.id`), `from_date`, `to_date` (the latter stored as `Y-m-d 23:59:00`), `description`, `holiday_color` (always `#008000`), `front_site` (0/1), `created_by` (staff id), `is_active` |
| `holiday_type` | `type`, `is_default`. The seeds are `1 Holiday`, `2 Vacation`, `3 Activity`, all with `is_default=1`, and their labels are translated through the lang file. |

### 2.3 URL table
| Controller/method | Purpose | Permission key |
|---|---|---|
| `admin/holiday/index` | List holidays for the current session, with a filter by type | `annual_calendar` can_view |
| `admin/holiday/add` (AJAX) | Create or update. POST `id` > 0 updates. | **none** |
| `admin/holiday/getholiday` | Fetch one entry for editing | **none** |
| `admin/holiday/delete_holiday` | Delete (POST `id`) | `annual_calendar` can_delete |
| `admin/holiday/holidaytype`, `editholidaytype/{id}` | Holiday type master | **none** in the controller. The sidebar uses `holiday_type` can_view (`database.sql` sidebar row 216). |
| `admin/holiday/add_holiday_type` | Insert or update a type, with uniqueness validation | **none** |
| `admin/holiday/delete_holiday_type/{id}` | Delete a type (GET) | **none** |
| `/annual_calendar` → `welcome/annual_calendar` (`config/routes.php:40`) | Public page, no login | public |

### 2.4 Controller → model → table
`admin/Holiday` and `Welcome::annual_calendar` both use `holiday_model` (`models/Holiday_model.php`, which extends `MY_Model`) to reach `annual_calendar`, `holiday_type`, `staff` and `staff_roles`. Writes are audited via `MY_Model::log()` (section 5).

### 2.5 Public page behaviour (`controllers/Welcome.php:1570-1588`)
- For each holiday type, the page shows a tab listing the current session's entries with `front_site=1`, ordered by date ascending.
- The page also shows an "all" table from `$this->holiday_model->get()` **without the front_site filter** (`Welcome.php:1583`). All five themes render it (`views/themes/*/pages/annual_calendar.php`, for example `default` at `:72-84`). **Entries not marked for the front site still appear publicly.** This is a bug.
- `description` is echoed unescaped (`views/themes/default/pages/annual_calendar.php:83`).

### 2.6 Interplay with attendance
- **There is none.** No attendance code reads `annual_calendar`. The grep for `annual_calendar` or `holiday` in controllers, models and libraries found only the calendar and holiday code.
- In attendance, a "holiday" is an **attendance type** (`attendence_type.id = 5`, "Holiday"/`H`). Teachers mark it per student or per day in `admin/Stuattendence` (`controllers/admin/Stuattendence.php:81`), `Staffattendance` (`:60`) and `Subjectattendence` (`:86`).
- Reports treat a date as off when it is a **Sunday** or when *any* student row on that date has type 5 (`Stuattendence_model::checkholidatbydate`, `models/Stuattendence_model.php:249-255`, used by `controllers/Attendencereports.php:284-286`). Sunday is hard-coded.
- The student attendance calendar shows type-5 days as grey "Holiday" events (`controllers/user/Attendence.php:123-132`).
- Consultants should note that declaring a holiday in the Annual Calendar does **not** block or auto-fill attendance. Staff must still mark "Holiday" in attendance.

### 2.7 Quirks
1. `add`, the type master methods and GET delete have no permission check. Default types (`is_default=1`) can be deleted or renamed. Deleting a type orphans `annual_calendar` rows, because there is no FK.
2. `Holiday_model::get()` left-joins `staff_roles`. A creator with multiple roles duplicates rows (`models/Holiday_model.php:61`) **(unverified if multi-role staff exist)**.
3. `from_date` is stored as a date, while `to_date` is stored with `23:59:00` (`controllers/admin/Holiday.php:81-82`).
4. The colour is fixed at `#008000` whatever the type (`:86`).

---

## 3. Chat

### 3.1 Purpose
One-to-one text chat inside the application between **staff↔staff** and **staff↔student**. There is no group chat, no attachments and no websockets. The feature relies entirely on **AJAX polling**.

### 3.2 Who can chat with whom
| Initiator | Can search/add | Code |
|---|---|---|
| Staff (admin panel) | Active staff (except self and existing contacts) and active students | `Chatuser_model::searchForUser` staff branch, `models/Chatuser_model.php:25` |
| Student / parent (user panel) | **Active staff only** | student branch, `:28` |

- Parents have no separate chat identity. The user panel resolves the chat user from the session's `student_id` (`controllers/user/Chat.php:29`, `Customlib::getStudentSessionUserID`). A parent therefore presumably chats **as the currently selected child**, and staff cannot tell whether the parent or the student is typing **(unverified: depends on how parent login fills `student.student_id`)**.
- Staff searching with superadmin restriction enabled hide Super Admin (role 7) from non-superadmins (`controllers/admin/Chat.php:162-194`).
- Menu gating: the staff icon requires module `chat` plus `chat` can_view (`views/layout/header.php:278-279`). The student and parent icon requires the `chat` module and the student module (`views/layout/student/header.php:262`). The seed `permission_student` row 17 enables it for student=1 and parent=1. **The controllers themselves check neither.**

### 3.3 Tables
| Table | Purpose |
|---|---|
| `chat_users` | One row per chat identity: `user_type` (`staff`/`student`), `staff_id` or `student_id`, `create_staff_id`/`create_student_id` (who added them), `is_active`. |
| `chat_connections` | A conversation: `chat_user_one`, `chat_user_two` (FK `chat_users`, cascade), `ip`, `time` (unused). |
| `chat_messages` | `message`, **`chat_user_id` = the recipient** (not the sender), `chat_connection_id`, `is_first` (the system "you are now connected" row), `is_read`, `ip`, `time`, `created_at` (client-supplied time). |
| `chat` (legacy) | Referenced by `Chat_model` (`load_page`, `reply`, `delete_message`, `chat_seen`, `chatdemo`). **It is not in `database.sql`**, so these legacy endpoints fail with DB errors and are dead code. |

The sender is implicit. In `_partialChatRecord.php`, a message is shown as "sent" when `chat_user_id` is the viewer's id and as "replies" otherwise. The UI labels therefore look inverted relative to the column name, but they work because the column stores the recipient. There is no sender column, so spoofing (see quirks) cannot be detected after the fact.

### 3.4 Message flow
1. **Add contact.** `adduser` → `Chatuser_model::addNewUser` / `addNewUserForStudent`. These create the missing `chat_users` rows and a new `chat_connections` row, then insert an `is_first=1` message. There is **no duplicate-connection check**, beyond search excluding existing contacts.
2. **Contact list.** `myuser` → `myUser()` returns connections, the last message and unread counts.
3. **Open a conversation.** `getChatRecord(chat_connection_id)` → `myChatAndUpdate()`. This marks as read every message where `chat_user_id` equals my id, then returns all messages of the connection.
4. **Send.** `newMessage(chat_connection_id, chat_to_user, message, time)` inserts a message after `xss_clean`.
5. **Poll.** `chatUpdate(chat_connection_id, last_chat_id)` returns messages with `id > last_chat_id` and marks them read.

### 3.5 Polling intervals (`views/admin/chat/chat.php`, `views/user/chat/index.php`)
| Timer | Interval | Endpoint |
|---|---|---|
| Open conversation refresh | **2 000 ms** | `chatUpdate` (`admin chat.php:245,400`, `user index.php:189,359`) |
| Unread badge | 15 000 ms | `mychatnotification` |
| New contacts | 25 000 ms | `mynewuser` |
| Clock | 1 000 ms | client-only |

At a 2 s interval, 100 users with chat open generate about 50 requests per second. Each request runs an UPDATE plus several unindexed-subquery SELECTs, and Admin_Controller bootstrap autoloads more than 90 models (`core/MY_Controller.php:19`). There is also a bug at `views/admin/chat/chat.php:204-208`: the 25 s timer handle is written to `intervalchat` instead of `intervalchatnew`. The 15 s timer handle is therefore lost and can never be cleared, so timers stack each time the contact list reloads. The same pattern appears in `views/user/chat/index.php:148-151`.

### 3.6 URL table
| Controller/method | Purpose | Permission |
|---|---|---|
| `admin/chat/index` | Chat UI | **none** (menu-only `chat` can_view) |
| `admin/chat/myuser`, `mynewuser`, `mychatnotification` | Contact list and unread counts | none |
| `admin/chat/searchuser`, `adduser` | Find and add a contact | none |
| `admin/chat/getChatRecord`, `chatUpdate`, `newMessage` | Read, poll and send | none, **no participant check** |
| `admin/chat/load_page`, `reply`, `load_message`, `user_list`, `delete_message/{id}/{sender}`, `chat_seen`, `dashbord`, `chatdemo` | Legacy, on the non-existent `chat` table | none |
| `user/chat/index`, `myuser`, `mynewuser`, `mychatnotification`, `searchuser`, `adduser`, `getChatRecord`, `chatUpdate`, `newMessage` | Student/parent equivalents | none |

### 3.7 Quirks and bugs
1. **IDOR: read any conversation.** `getChatRecord` loads the connection by the POSTed id and returns all of its messages (`controllers/admin/Chat.php:222-241`, `controllers/user/Chat.php:44-65`, `models/Chatuser_model.php:85-95`). It never checks that the caller is `chat_user_one` or `chat_user_two`. A student can enumerate `chat_connection_id` values and read staff↔staff conversations. `chatUpdate` behaves the same way (`admin :260`, `user :86`).
2. **IDOR / spoofing: write into any conversation.** `newMessage` trusts both `chat_connection_id` and `chat_to_user` from POST (`controllers/admin/Chat.php:243-258`, `controllers/user/Chat.php:67-84`). A message can be injected into someone else's thread, and it appears to come from the other participant.
3. **SQL injection.** `searchForUser` concatenates `$keyword` (`models/Chatuser_model.php:25,28`). `getLastMessages`, `myChatAndUpdate` and `getUpdatedchat` concatenate `chat_connection_id` and `last_chat_id` (`:68,91,138`), and `mynewuser` joins raw `users[]` values (`:276-280`). `xss_clean` does not neutralise quotes, so these are injectable **(exploitability unverified, but the pattern is plainly unsafe)**.
4. **Stored XSS risk.** Messages are printed raw with `<?php echo $chat_value->message; ?>` (`views/admin/chat/_partialChatRecord.php`, `_chatupdate.php`, and the user equivalents). They are filtered only by `security->xss_clean()` on insert.
5. `created_at` comes from a client-supplied `time` (`controllers/admin/Chat.php:252`), so timestamps can be forged.
6. `user/Chat::getChatRecord` and `chatUpdate` dereference `$chat_user->id` when the student has no `chat_users` row yet, which throws a PHP error (`controllers/user/Chat.php:56,95`).
7. `admin/Chat::searchuser`: if the role is not 7 and there is no `admin` session, `$result` is undefined (`:165-196`).
8. `admin/Chat::load_page` and `chatdemo` load `audit_model->get()` (the whole audit log) into chat views (`:53,69`). This is legacy code, but it exposes the audit log without a permission check if the view renders it **(unverified whether the views output `resultlist`)**.
9. There is no delete, edit, block, attachment or typing indicator. `media_storage` is loaded but unused (`:11`).

---

## 4. Notice Board / Notifications

### 4.1 Purpose
Staff publish **notices** (title, message, notice date, publish date and an attachment) to chosen audiences: Student, Parent and one or more staff roles. The same form can also push the notice by e-mail, SMS (with a DLT template id) and mobile push (FCM). Each notice tracks read status per user.

### 4.2 Tables
| Table | Purpose |
|---|---|
| `send_notification` | The notice: `title` (varchar 50), `message`, `date`, `publish_date`, `attachment` (single filename), `visible_student`/`visible_parent`/`visible_staff` (`Yes`/`No`), `created_by` (user_type), `created_id` (staff id). |
| `notification_roles` | Staff roles that may see the notice (`send_notification_id`, `role_id`). Super Admin (role 7) is **always** added (`controllers/admin/Notification.php:450-453`). |
| `read_notification` | Read receipts: `notification_id` plus one of `student_id`, `parent_id` or `staff_id`. |
| `notification_setting` | Event-template matrix for system events (fee submission, exam result, absent, etc.): `is_mail`, `is_sms`, `is_notification` (push), recipient flags, `subject`, `template_id`, `template`, `variables`. |

### 4.3 URL table
| Controller/method | Purpose | Permission key |
|---|---|---|
| `admin/notification/index` | Notice list, filtered to notices targeting the viewer's role (Super Admin sees all) | `notice_board` can_view |
| `admin/notification/add` | Create and dispatch | `notice_board` can_add |
| `admin/notification/edit/{id}` | Edit (and re-dispatch if the channels are ticked) | `notice_board` can_edit, **or** the caller created the notice |
| `admin/notification/delete/{id}` | Delete plus unlink the file | `notice_board` **can_edit** (not can_delete), or the creator |
| `admin/notification/notification` | AJAX detail modal | none |
| `admin/notification/read` | Mark read (staff) | none |
| `admin/notification/download/{id}` | Download the attachment | none |
| `admin/notification/setting` | System-event channel matrix (mail/SMS/push/recipients) | `notification_setting` can_view (the POST update also needs only can_view) |
| `admin/notification/gettemplate`, `savetemplate` | Edit event templates | **none** |
| `user/notification/index` | Student/parent notice list (filtered to `publish_date <= today` in PHP) | Student_Controller |
| `user/notification/updatestatus`, `read`, `notification`, `download/{id}` | Read receipt, detail, file | none |

### 4.4 Dispatch logic (`admin/Notification::add`, `controllers/admin/Notification.php:298-480`)
1. Attachments: multiple files go to `uploads/notice_board_images/` with the names `time().rand().ext`. They are validated by `multihandle_upload` against `filetype_model`.
2. Recipients are built from the `visible[]` selections:
   - `student`: **all** students from `student_model->getStudents()`. There is no class/section targeting **(unverified: whether this is limited to the current session)**.
   - `parent`: the same list, using guardian e-mail, phone and `parent_app_key`.
   - numeric role id: `staff_model->getEmployeeByRoleID`.
3. If the mail, SMS or mobile_notification boxes are ticked, the notice is sent **synchronously in a loop** during the request, regardless of `publish_date`. Push goes only to students and parents that have an app key.
4. Rows are saved via `notification_model->insertBatch()`, together with `notification_roles`.

### 4.5 Read tracking and unread counts
| Audience | Unread source | Mark read |
|---|---|---|
| Staff dashboard | `getUnreadStaffNotification($staffid,$role_id)` (`models/Notification_model.php:62-69`, used at `controllers/admin/Admin.php:56`) | `admin/notification/read` → `updateStatusforStaff` |
| Student | `countUnreadNotificationStudent` via `Customlib` (`libraries/Customlib.php:812`) and `getUnreadStudentNotification` (`controllers/user/User.php:357`) | `updateStatus` / `updateStatusforStudent` |
| Parent | `countUnreadNotificationParent` (`Customlib.php:808`) | `updateStatusforParent` |

### 4.6 Pushnotification library (FCM)
`libraries/Pushnotification.php` uses the Google `ServiceAccountCredentials` against the FCM HTTP v1 endpoint for a **vendor-hard-coded Firebase project** (`:18`), with a service-account key file on disk. The key contents are not reproduced here. A fresh OAuth token is fetched on **every** `send()` call, meaning once per recipient in the loop (`:28-41`). It is also used by `Mailsmsconf` for event notifications when `notification_setting.is_notification=1` (`libraries/Mailsmsconf.php:47-57,101,129`). Schools using their own mobile app must change the project URL and key **(unverified whether a settings UI exists for this)**.

### 4.7 Quirks and bugs
1. **SQL injection.** `Notification_model::get($id)` concatenates `$id` into raw SQL (`models/Notification_model.php:28-29`). It is reachable with POST `message_id` at `admin/notification/notification` (`controllers/admin/Notification.php:221-222`). Any staff member can call it, since there is no permission check.
2. **Staff read receipt bug.** `updateStatusforStaff` looks for an existing row by `parent_id = staff_id` (`models/Notification_model.php:278`). The row is never found, so every "read" click inserts a duplicate row.
3. **Parent unread query ignores the parent.** `getUnreadParentNotification` joins `read_notification` without a `parent_id` condition (`:79-84`). Once any student, parent or staff member reads the notice, it counts as read for all parents. The student variant also has no `publish_date` filter (`:71-77`).
4. **Staff unread query** compares `visible_staff='yes'` while the code writes `"Yes"`. This works only under a case-insensitive collation (utf8mb3_general_ci). It also has no `publish_date` filter, so future notices show immediately on the dashboard (`:62-69`).
5. **Only the last attachment is stored.** The loop overwrites `$img_name`, so the column keeps one file and the others are orphaned in `uploads/` (`controllers/admin/Notification.php:337-345,464`). When no file is uploaded on add, `$img_name` is undefined, which raises a PHP warning and stores NULL.
6. **Edit** overwrites `created_id` with the editor (`:676`). This can transfer ownership, which then governs edit and delete rights. It also deletes the old file from the **wrong folder** `uploads/school_income` (`:686`), and it re-sends mail, SMS and push if the boxes are ticked.
7. **Delete** checks `can_edit` instead of `can_delete` (`:40`) and calls `unlink()` even when `attachment` is empty (`:46`).
8. **Attachment IDOR.** `user/notification/download/{id}` and `notification` fetch any notice by id without checking audience or publish date (`controllers/user/Notification.php:72-76,78-99`). Students can read staff-only notices.
9. `savetemplate` and `gettemplate` have no permission check, so any staff member can change system SMS/e-mail templates (`controllers/admin/Notification.php:128-172`).
10. Emails and SMS are sent synchronously, so a whole-school notice can hit the PHP time limit.

---

## 5. Audit Trail & User Log

### 5.1 How the audit trail is captured
- There are **no DB triggers**. The only hook is the maintenance `pre_system` hook (`config/hooks.php`, `hooks/maintenance_hook.php`).
- Auditing is done by explicit calls to `MY_Model::log($message, $record_id, $action)` (`core/MY_Model.php:12-42`) inside model write methods, usually within `trans_start()` and `trans_complete()` (for example `models/Holiday_model.php:17-20`). About **100 models** call `$this->log(`. Models that extend `CI_Model` do not, for example `Calendar_model`, `Chatuser_model` and `Notification_model` (for `send_notification`). Calendar, chat and notice edits are therefore **not audited**.
- Row written to `logs`: `message` (for example "Record updated On holiday master id 5"), `record_id`, `user_id = Customlib::getStaffID()`, `action` (Insert/Update/Delete), `ip_address`, `platform`, `agent` (browser and version, varchar 50), `time`.
- No before/after values are stored.

### 5.2 How the user log is captured
`Customlib::setUserLog()` (`libraries/Customlib.php:1439-1461`) inserts into `userlog`: `user` (username), `role`, `class_section_id` (students), `ipaddress`, `user_agent` ("Browser ver, Platform") and `login_datetime`. It is called on successful login only:
- Staff: `controllers/Site.php:161`
- Student: `:528`
- Parent: `:566`

Logout, failed logins and API/mobile logins are not recorded **(unverified for the API module)**.

### 5.3 URL table
| Controller/method | Purpose | Permission (expected) | Actual check |
|---|---|---|---|
| `admin/audit/index` | Audit Trail report page | `audit_trail_report` can_view (sidebar) | **none** |
| `admin/audit/getDatatable` | Server-side DataTable (`Audit_model::getAllRecord`, joined to `staff`) | same | **none** |
| `admin/audit/delete` | **TRUNCATE `logs`** | (delete) | **none** |
| `admin/userlog/index` | User Log page (All / Staff / Student / Parent tabs) | `user_log` can_view | **none** |
| `admin/userlog/getDatatable`, `getStaffDatatable`, `getStudentDatatable`, `getParentDatatable` | DataTables | same | **none** |
| `admin/userlog/delete` | **TRUNCATE `userlog`** | (delete) | **none** |

The permission keys exist in the seed (`database.sql:2675-2676`, sidebar rows `:4045-4046`), but `controllers/admin/Audit.php` and `controllers/admin/Userlog.php` never call `rbac->hasPrivilege`.

### 5.4 Quirks and bugs
1. **Any logged-in staff member can wipe the audit trail and login history** with a single POST or GET to `admin/audit/delete` (`controllers/admin/Audit.php:68-73` → `models/Audit_model.php:44-47`) or `admin/userlog/delete` (`controllers/admin/Userlog.php:148-153`). The log is not tamper-evident, and truncation is itself not logged.
2. **Missing view permission checks** on both report controllers. A Teacher who knows the URL can see IP addresses and user agents for everyone.
3. `Audit_model::getAllRecord` uses an **INNER JOIN** on staff (`models/Audit_model.php:30`). Log rows written from student/parent sessions (`user_id` NULL) or by deleted staff are silently hidden from the report.
4. `logs.agent` is varchar(50), so long browser strings are truncated. `logs.created_at` is never filled.
5. `userlog.login_datetime` is declared `ON UPDATE CURRENT_TIMESTAMP`. Any update to a row would change the login time, although nothing updates these rows today.
6. There is no retention or rotation. Both tables grow without bound, and the only clean-up is the full truncate.

---

## 6. Reports summary

| Report | Location | Source |
|---|---|---|
| Audit Trail Report | Reports → Audit Trail (`admin/audit`) | `logs` ⨝ `staff` |
| User Log | Reports → User Log (`admin/userlog`) | `userlog` ⨝ `class_sections` (student) |
| Notice list | Communicate → Notice Board | `send_notification` |
| Annual Calendar list | Annual Calendar menu / public `/annual_calendar` | `annual_calendar` |
| Calendar / To-do | Dashboard widget, top-bar icon | `events` ∪ `annual_calendar` |

There is no chat report or chat export.

## 7. Recommendations (for the backlog)
1. Add a participant check in the chat controllers. Resolve `chat_connection_id` and require the caller's `chat_users.id` to be one of its two members. Derive `chat_to_user` on the server.
2. Parameterise all raw SQL in `Chatuser_model` and `Notification_model::get`.
3. Escape output with `htmlspecialchars` in the chat, calendar, notice and annual-calendar views.
4. Add `rbac->hasPrivilege` checks to `Audit`, `Userlog`, `Holiday::add` and the type methods, `Calendar::saveevent`/`markcomplete`, `Notification::savetemplate`, and the chat controllers (`chat` can_view). Remove or protect the truncate endpoints.
5. Add ownership checks to all `user/calendar/*` event mutations and to admin `addtodo`/`delete_event`.
6. Fix `updateStatusforStaff` (`parent_id` → `staff_id`), the parent unread query, attachment handling, and the edit file-delete path.
7. Replace the 2 s polling with long-polling or a websocket or SSE service, or at least back off to 5-10 s and fix the timer-handle leak.
8. Decide whether the Annual Calendar should drive attendance (auto-mark holiday, skip working days) and whether the weekly off day should come from settings rather than hard-coded Sunday.
