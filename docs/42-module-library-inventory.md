# 42 — Library and Inventory Modules

> Scope: Smart School (QDOCS), CodeIgniter 3.1.13. Paths are relative to `application/` unless stated otherwise.
> Audience: developers and functional consultants.
> Method: static reading of controllers, models, views and `controllers/install/database.sql`. Nothing was run. Anything marked **(unverified)** was inferred and not confirmed at runtime.

---

## 0. Shared context

| Item | Detail |
|---|---|
| Base controllers | Admin screens extend `Admin_Controller`. Student and parent screens extend `Student_Controller` (`core/MY_Controller.php:111`). |
| Model loading | Every model used here is autoloaded in `MY_Controller` (`core/MY_Controller.php:19`), including `librarian_model`, `librarymanagement_model`, `librarymember_model`, `bookissue_model`, `item_model`, `itemcategory_model`, `itemstore_model`, `itemsupplier_model`, `itemstock_model` and `itemissue_model`. |
| RBAC | `$this->rbac->hasPrivilege('<short_code>', 'can_view|can_add|can_edit|can_delete')`. Short codes come from `permission_category` (`database.sql:2541+`). |
| Permission group | Library is group 9 and Inventory is group 10. Reports are group 14. |
| Module toggle | The sidebar entries check `module_lib->hasActive('library')` and `studentmodule_lib->hasActive('library')` (`views/layout/student/header.php:524`). The **controllers do not check** whether the module is enabled. |
| CSRF / XSS | `csrf_protection = FALSE` and `global_xss_filtering = FALSE` (`config/config.php:428,444`). The code applies `xss_clean` field by field. |
| Audit log | Most model writes call `MY_Model::log()` to add an audit row saying "Insert/Update/Delete On <table> id N". |
| Notifications | **None.** No email, SMS or push is sent for book issue, due date, return or inventory events. `Mailgateway`/`Smsgateway` load `librarian_model` (`libraries/Mailgateway.php:19`, `libraries/Smsgateway.php:20`) but have no library templates. No cron job sends overdue reminders (`controllers/Cron.php` has no book or item references). |

### Permission short codes (from `database.sql`)

| id | Group | Name | short_code | view/add/edit/delete enabled |
|---|---|---|---|---|
| 28 | Library | Books List | `books` | 1/1/1/1 |
| 29 | Library | Issue Return | `issue_return` | 1/0/0/0 |
| 30 | Library | Add Staff Member | `add_staff_member` | 1/0/0/0 |
| 123 | Library | Add Student | `add_student` | 1/0/0/0 |
| 31 | Inventory | Issue Item | `issue_item` | 1/1/1/1 |
| 32 | Inventory | Add Item Stock | `item_stock` | 1/1/1/1 |
| 33 | Inventory | Add Item | `item` | 1/1/1/1 |
| 34 | Inventory | Item Store | `store` | 1/1/1/1 |
| 35 | Inventory | Item Supplier | `supplier` | 1/1/1/1 |
| 104 | Inventory | Item Category | `item_category` | 1/1/1/1 |
| 178–183, 221 | Reports | Book Issue / Book Due / Book Inventory / Stock / Add Item / Issue Item / Book Issue Return report | `book_issue_report`, `book_due_report`, `book_inventory_report`, `stock_report`, `add_item_report`, `issue_item_report`, `book_issue_return_report` | view only |

---

## 1. Library module

### 1.1 Purpose

The Library module keeps a catalogue of book titles, each with a copy count (`qty`). Students and staff become library members, each with an optional library card number. The librarian issues books against a due-return date and records returns. Students and parents get a read-only view of the catalogue and of the student's own issued books.

### 1.2 Features by role

| Role | Capabilities |
|---|---|
| Admin / Librarian (with the `books` privilege) | Add, edit and delete books. List books in a server-side DataTable with live available count. Import books from CSV. Download the sample CSV. |
| Admin / Librarian (with `add_student`) | Search students by class/section or keyword. Add a student as a library member with an optional card no. Surrender a membership. |
| Admin / Librarian (with `add_staff_member`, in theory) | List staff. Add a staff member as a member (`member_type='teacher'`). Surrender a membership. The controller does **not** check this key (see Quirks). |
| Admin / Librarian (with `issue_return`) | List members. Open a member and issue a book with a due date. Return a book with a chosen return date. |
| Staff with report privileges | See the Book Issue, Book Due, Book Inventory and Book Issue-Return reports. The dashboard shows a book overview widget. |
| Student / Parent (`Student_Controller`) | `user/book` lists every book. `user/book/issue` lists the logged-in or selected student's issued and returned books. The student dashboard also shows issued books (`controllers/user/User.php:505-508`). |

Library membership has no fine, borrowing limit, reservation or renewal feature. None of these exist in the code.

### 1.3 URL table (Library)

| URL (controller/method) | Purpose | Permission checked in code |
|---|---|---|
| `admin/book/index` | Old add-book page with the full list | `books.can_view` |
| `admin/book/getall` | Book list page (the DataTable shell) | `books.can_view` |
| `admin/book/getbooklist` (AJAX) | DataTable JSON with qty and available | **none** (the edit/delete buttons are gated by `books.can_edit` and `books.can_delete`) |
| `admin/book/create` | Add book (POST) | `books.can_add` |
| `admin/book/edit/{id}` | Edit book | `books.can_edit` |
| `admin/book/delete/{id}` | Delete book and all its issue history | `books.can_delete` |
| `admin/book/getAvailQuantity` (AJAX POST `book_id`) | Available copies for the issue form | **none** |
| `admin/book/import` | CSV import form and handler | **none** |
| `admin/book/import_new` (AJAX) | Alternative JSON import with no view reference found | **none** |
| `admin/book/exportformat` | Download `backend/import/import_book_sample_file.csv` | **none** |
| `admin/book/issue_report` | Legacy "issued books" page | **none**. The page is broken (see Q-L9). |
| `admin/book/issue_returnreport` | Book Issue-Return report page | **none**. Only the menu link checks `book_issue_return_report` (`views/reports/_library.php:18`). |
| `admin/book/dtbookissuereturnreportlist` (AJAX) | Data for the above | **none** |
| `admin/member/index` | Member list for students and staff | `issue_return.can_view` |
| `admin/member/issue/{libMemberId}` | Member detail and the issue form (GET and POST) | `issue_return.can_view` (the issue POST also only needs view) |
| `admin/member/bookreturn` (AJAX) | Mark an issue as returned | **none** |
| `admin/member/student` | Student search used to grant membership | `add_student.can_view` |
| `admin/member/add` (AJAX) | Create a student membership | **none** |
| `admin/member/teacher` | Staff list used to grant membership | **none** (`add_staff_member` is never checked) |
| `admin/member/addteacher` (AJAX) | Create a staff membership | **none** |
| `admin/member/surrender` (AJAX) | Delete a membership **and all its issues** | **none** |
| `user/book/index` | Student/parent catalogue | login only |
| `user/book/issue` | Student/parent issued-books list | login only |
| `user/book/create`, `user/book/edit/{id}`, `user/book/delete/{id}` | Legacy write actions that remain reachable from the student panel | **login only**. This is a serious bug (see Q-L1). |
| `report/library` | Library reports landing page | none (links are gated in the view) |
| `report/studentbookissuereport` + `report/dtbookissuereportlist` | Book Issue report | **none** in the controller (link gated by `book_issue_report`) |
| `report/bookduereport` + `report/dtbookduereportlist` | Book Due report | **none** in the controller (link gated by `book_due_report`) |
| `report/bookinventory` + `report/dtbookinventoryreportlist` | Book Inventory report | **none** in the controller (link gated by `book_inventory_report`) |

### 1.4 Controller → model → table mapping

| Controller | Model(s) | Tables |
|---|---|---|
| `admin/Book` | `book_model`, `bookissue_model`, `teacher_model` | `books`, `book_issues`, `libarary_members`, `staff`, `students` |
| `admin/Member` | `librarymember_model`, `librarymanagement_model`, `bookissue_model`, `book_model`, `student_model`, `teacher_model`, `staff_model` | `libarary_members`, `book_issues`, `books`, `students`, `student_session`, `sessions`, `staff`, `roles` |
| `user/Book` | `book_model`, `librarymember_model` → `bookissue_model` | `books`, `libarary_members`, `book_issues` |
| `Report` (library parts) | `bookissue_model`, `book_model`, `staff_model` | same as above plus `staff_roles` |
| `admin/Admin` (dashboard) | `book_model::bookoverview`, `bookissue_model::dueforreturn/forreturn` (`controllers/admin/Admin.php:367-392`) | `books`, `book_issues` |
| none (legacy) | `librarian_model` | `librarians`, `users`. The `librarians` table **does not exist** in `database.sql`, so this is dead code. |

Model roles:

- **`Librarymanagement_model`**: CRUD on `libarary_members`, plus the card-number uniqueness check `check_data_exists`.
- **`Librarymember_model`**: read side. `get()` builds the member list as a student UNION staff query. It also holds `checkIsMember`, `getByMemberID` and `surrender`.
- **`Bookissue_model`**: issue CRUD, availability, validation callbacks and report queries.

### 1.5 Schema (from `database.sql`)

| Table | Key columns | Notes |
|---|---|---|
| `books` | `id`, `book_title` (NN), `book_no` (NN), `isbn_no` (NN), `subject`, `rack_no` (NN), `publish`, `author`, `qty` int, `perunitcost` float(10,2), `postdate` date, `description`, `available` ('yes'), `is_active` ('no') | `available` and `is_active` are never maintained by the code. `postdate` is the date the book was added and filters the inventory report. |
| `book_issues` | `id`, `book_id` (FK → books, CASCADE), `member_id` (FK → libarary_members, CASCADE), `issue_date`, `duereturn_date`, `return_date`, `is_returned` int default 0 | One row equals one copy issued. `is_returned`: 0 = out, 1 = returned. |
| `libarary_members` (sic) | `id`, `library_card_no` varchar(50) nullable, `member_type` ('student' / 'teacher'), `member_id` (students.id or staff.id), `is_active` | No unique constraint on `(member_type, member_id)` or `library_card_no`. |

### 1.6 Business rules

**Availability calculation.** Availability is computed live and never stored:

```
available = books.qty − COUNT(book_issues WHERE book_id = X AND is_returned = 0)
```

The same formula is written out in several places: `Book_model::getbooklist` (`models/Book_model.php:44`), `getBookwithQty` (:52), `bookinventory` (:182), `bookoverview` (:194), `Bookissue_model::getAvailQuantity` (`models/Bookissue_model.php:166`) and `checkAvailQuantity` (:205). The DataTable displays `qty − total_issue` (`controllers/admin/Book.php:380`).

**Issue rules** (`Member::issue`, `controllers/admin/Member.php:62-104`, and validator `Bookissue_model::valid_check_exists`, :171-190):

1. `return_date` (labelled "Due Return Date") is required. It defaults to **today** in the form (`views/admin/librarian/issue.php:98`). No default loan period exists, and nothing checks that the due date is on or after the issue date.
2. `book_id` is required. The book must have `available > 0` (`checkAvailQuantity`), otherwise the "book_not_available" message is shown.
3. The same member cannot hold a second unreturned copy of the same title (`checkBookIssuedOrNot`), otherwise the "book_already_issued" message is shown.
4. `issue_date` is forced to the server date (`date('Y-m-d')`). It cannot be back-dated.
5. The number of different titles a member may hold is **unlimited**, and the rules do not differ between students and staff.
6. **Race condition:** the availability check and the insert are separate statements with no row lock (`Member.php:79` then `:92`). Two librarians who issue the last copy at the same moment can both succeed, which makes availability negative.
7. The book dropdown lists **all** books, including those with zero availability (`Member.php:76`). An AJAX call to `admin/book/getAvailQuantity` shows the count next to the dropdown (`issue.php:233-235`).

**Return rules** (`Member::bookreturn`, :106-133):

- It updates `book_issues` by `id`, setting `return_date = <posted date>` and `is_returned = 1`.
- `member_id` is validated as required but is **not used** in the update. Any issue id can be returned from any member screen.
- There is no check that the issue is still open, so a returned issue can be "returned" again with a new date. There is also no check that the return date is on or after `issue_date`.
- **No fine or late fee** is calculated or stored. Overdue status is only visible by comparing `duereturn_date` with today in reports. Nothing flags it explicitly.

**Membership and card numbers** (`Member::add` / `addteacher`, :185-284):

- The library card number is **optional** and free text. If it is supplied, it must be unique across all members (`check_cardno_exists` → `Librarymanagement_model::check_data_exists`, `models/Librarymanagement_model.php:105`). Blank card numbers are allowed any number of times.
- No auto-generated member code exists. The effective "member ID" shown in reports is `libarary_members.id`.
- Nothing stops the same student or staff member from being added twice (no check on `member_id` plus `member_type`). The UI hides the button once a member exists **(unverified)**, but the server does not enforce it.
- Staff members are always stored as `member_type='teacher'` whatever their role.
- The member list shows only **active** students (`students.is_active='yes'`, `models/Librarymember_model.php:24`). Inactive students' memberships and open issues become invisible there but still count against availability.
- **Surrender** (`Librarymember_model::surrender`, :87-114) deletes the membership row **and deletes all of the member's `book_issues` rows, returned or not**. Books still out are silently put back into availability and their history is lost. There is no guard that says "return books first".

**Book deletion.** `Book_model::remove` deletes the book and all of its `book_issues` (`models/Book_model.php:69-72`). The FK is also `ON DELETE CASCADE`.

**Book edit.** `qty` can be reduced below the number of copies currently issued, which gives negative availability. `qty` must be numeric but is not required and may be negative (`Book.php:56,109`).

**Hiding the Super Admin.** When `superadmin_visible` is disabled and the viewer is not role 7 (Super Admin), staff who are Super Admins are filtered out of member lists and reports (`Member.php:29-53`, `Bookissue_model.php:124-131`, `Report.php` dtbook* methods).

### 1.7 CSV import (`Book::import`, `controllers/admin/Book.php:173-228`)

- Expected columns: `book_title, book_no, isbn_no, subject, rack_no, publish, author, qty, perunitcost, postdate, description, available` (:175). The sample file is `backend/import/import_book_sample_file.csv`.
- Validation (`handle_csv_upload`, :270) checks only the MIME type and extension.
- Each row is converted to UTF-8, and `perunitcost` goes through `convertCurrencyFormatToBaseAmount`. The rows are then written with `insert_batch('books', $result)` (:214). This means:
  - CSV headers become **column names** directly. Unknown or misspelled headers cause a DB error, and an attacker-chosen header could set columns such as `is_active` or `id`.
  - There is no per-row validation: required title, numeric qty, duplicate `book_no`/ISBN checks are all missing.
  - `postdate` is inserted as typed. It is not converted from the school date format, so a non-ISO date may be stored as `0000-00-00` or rejected **(unverified; depends on sql_mode)**.
  - If the file extension is not `csv`, `$result` and `$rowcount` are undefined when the flash message is built (:225).

### 1.8 Student / parent view (`controllers/user/Book.php`)

- `index` lists all books through `book_model->listbook()`. The view does not show availability **(unverified)**.
- `issue` reads the session `student_id` through `customlib->getStudentSessionUserID()` (`libraries/Customlib.php:747`). For parents this is the currently selected child. It then calls `checkIsMember('student', id)` → `book_issuedByMemberID`, which lists titles with issue, due and return dates.

### 1.9 Reports (Library)

| Report | Controller / data source | Filter | Rows included |
|---|---|---|---|
| Book Issue report | `Report::studentbookissuereport`, `dtbookissuereportlist` → `Bookissue_model::studentBookIssue_report` (`models/Bookissue_model.php:215`) | `issue_date` in search period; optional `members_type` | Only books **not yet returned** (`is_returned=0`) |
| Book Due report | `Report::bookduereport`, `dtbookduereportlist` → `bookduereport` (:232) | `duereturn_date` in period; optional `members_type` | Open issues due in the period. This includes items not yet overdue, so it is not a true overdue report. |
| Book Inventory report | `Report::bookinventory`, `dtbookinventoryreportlist` → `Book_model::bookinventory` (`models/Book_model.php:179`) | `books.postdate` (acquisition date) in period | Each book with qty, available, and issued (computed as `qty − (qty − total_issue)`) |
| Book Issue-Return report | `admin/book/issue_returnreport`, `dtbookissuereturnreportlist` → `getissuereturnMemberBooks` (:116) | `issue_date` in period, **applied to the student half only** | Returned issues (`is_returned=1`) |
| Dashboard widget | `Admin.php:367-392` | Current period | Total qty, issued, available, "due for return" count (open issues whose due date is in the period), "for return" count |

### 1.10 Quirks and bugs: Library

| # | Severity | Finding | Location |
|---|---|---|---|
| Q-L1 | **High** | Any logged-in student or parent can call `user/book/create`, `user/book/edit/{id}` and `user/book/delete/{id}` to create, modify or **delete books**, including their issue history through `remove`. `Student_Controller` has no RBAC and the methods have no checks. They also render admin views and redirect to admin URLs. | `controllers/user/Book.php:24-94` |
| Q-L2 | **High** | SQL injection: `$id` from POST `book_id` is concatenated into raw SQL, and `getAvailQuantity` has no privilege check. | `models/Bookissue_model.php:166,205`; `controllers/admin/Book.php:161-171` |
| Q-L3 | **High** | SQL injection: POST `member_id` and `book_id` are concatenated in `checkBookIssuedOrNot`. | `models/Bookissue_model.php:194` |
| Q-L4 | **High** | SQL injection: raw `$_POST['members_type']` is concatenated in the Issue and Due report queries. | `models/Bookissue_model.php:220,236` |
| Q-L5 | High | `bookreturn`, `add`, `addteacher`, `surrender`, `teacher`, `import`, `import_new` and `exportformat` have **no permission checks**. With CSRF disabled, a forged request can surrender memberships and wipe history. | `controllers/admin/Member.php:106,185,236,248,286`; `controllers/admin/Book.php:173,230,309` |
| Q-L6 | High | Surrendering a membership deletes all of that member's issue records, including books not yet returned. Inventory is restored and history is lost. | `models/Librarymember_model.php:98-99` |
| Q-L7 | Medium | Race condition: the availability check and the insert are not atomic (no transaction or lock around both), so over-issue is possible. | `controllers/admin/Member.php:79-92` |
| Q-L8 | Medium | Issuing a book requires only `issue_return.can_view`. The key has add/edit/delete disabled in `permission_category`, so view-only staff can issue and return. | `Member.php:64`; `database.sql:2565` |
| Q-L9 | Medium | `getissueMemberBooks` UNION has 13 columns in the first SELECT and 14 in the second (extra `students.middlename`, alias typo `adminssion`). MySQL raises "different number of columns", so `admin/book/issue_report` is broken. No menu link to it was found. | `models/Bookissue_model.php:111` |
| Q-L10 | Medium | Issue-Return report: the date `$condition` is appended only to the student SELECT and the Super Admin filter `$condition2` only to the staff SELECT. Staff returns ignore the date range. | `models/Bookissue_model.php:133-136` |
| Q-L11 | Medium | `Book::edit` takes the record id from POST `id` rather than the URL `$id`, so a tampered form can overwrite a different book. | `controllers/admin/Book.php:126` |
| Q-L12 | Low | The permission key `add_staff_member` is defined but never checked. `Member::teacher` is open to all staff. | `controllers/admin/Member.php:236` |
| Q-L13 | Low | Report controllers do not check `book_*_report` privileges. Only the view links are hidden. | `controllers/Report.php:433,445,458,1666,1755,1843` |
| Q-L14 | Low | `getbooklist` (full catalogue JSON) has no `books.can_view` check. | `controllers/admin/Book.php:347` |
| Q-L15 | Low | Table name is misspelled as `libarary_members`. Keep it when writing SQL. | schema |
| Q-L16 | Low | `librarian_model` targets a `librarians` table that does not exist in the install schema. It is dead or legacy code. | `models/Librarian_model.php:23-26` |
| Q-L17 | Low | Copy-paste leftovers: `Book_model` contains fee methods (`check_Exits_group`, `getTypeByFeecategory`), and titles such as 'Fees Master List' appear in `Book::delete`. | `models/Book_model.php:150-177`; `Book.php:155` |
| Q-L18 | Low | Surrender JS disables **all** surrender buttons (`$('.surrender-teacher')`), not only the clicked one. | `views/admin/member/teacher.php:165` |
| Q-L19 | Info | `books.available` and `is_active` columns are never used for availability. The import field list includes `available`, which will be written if present. | schema; `Book.php:175` |
| Q-L20 | Info | `user/Book::edit` sets `postdate = ""` when empty and uses the invalid attribute `feemaster="alert..."` in its flash message. | `controllers/user/Book.php:81,85` |

---

## 2. Inventory module

### 2.1 Purpose

The Inventory module tracks consumable and non-consumable school items. Master data covers categories, stores (locations) and suppliers. Items have a unit of measure. Stock is added through purchase entries with a price and an optional attachment such as an invoice. Items can be issued to staff members, selected by role, and later returned. Stock on hand is always derived from the stock entries and the open issues.

### 2.2 Features by role

| Role | Capabilities |
|---|---|
| `item_category` holders | Maintain categories (name and description). |
| `store` holders | Maintain stores (name, code and description). |
| `supplier` holders | Maintain suppliers (name, phone, email, address, contact person and description). |
| `item` holders | Maintain items (category, name, unit, description). Item names are unique within a category. |
| `item_stock` holders | Add stock entries (item, supplier, store, +/− quantity, purchase price, date, description, attachment). Edit and delete entries. Download attachments. |
| `issue_item` holders | Issue an item quantity to a staff member (the role filter picks the user) with issue date, planned return date and note. Mark returned. Delete an issue. |
| Report holders | Stock report, Add Item report and Issue Item report. |

Issuing only goes to **staff**. The `account_type` field is a role id, and there is no issue-to-student path.

### 2.3 URL table (Inventory)

| URL | Purpose | Permission checked |
|---|---|---|
| `admin/itemcategory/index` / `create` / `edit/{id}` / `delete/{id}` | Category CRUD | `item_category` view/add/edit/delete |
| `admin/itemstore/index` / `create` / `edit/{id}` / `delete/{id}` | Store CRUD | `store` view/add/edit/delete |
| `admin/itemsupplier/index` / `create` / `edit/{id}` / `delete/{id}` | Supplier CRUD | `supplier` view/add/edit/delete |
| `admin/item/index` (GET list, POST add) | Item list and add | `item.can_view`. **Adding needs only view** (`Item.php:18`). |
| `admin/item/edit/{id}` | Edit item | `item.can_edit` |
| `admin/item/delete/{id}` | Delete item | `item.can_delete` |
| `admin/item/getAvailQuantity?item_id=` (AJAX GET) | Available stock | **none** |
| `admin/item/download/...` | Legacy item photo download | **none** (broken, see Q-I9) |
| `admin/itemstock/index` (GET list, POST add) | Stock entries list and add | `item_stock.can_view`. **Adding needs only view** (`Itemstock.php:19`). |
| `admin/itemstock/edit/{id}` | Edit stock entry | `item_stock.can_edit` |
| `admin/itemstock/delete/{id}` | Delete stock entry and its attachment | `item_stock.can_delete` |
| `admin/itemstock/download/{id}` | Download attachment | **none** |
| `admin/itemstock/getItemByCategory`, `getItemunit` (AJAX) | Dropdown helpers | **none** |
| `admin/issueitem/index` | Issue list page | `issue_item.can_view` |
| `admin/issueitem/getitemlist` (AJAX) | Issue list DataTable | **none** (delete button gated by `issue_item.can_delete`) |
| `admin/issueitem/create` | Issue form | **none** |
| `admin/issueitem/add` (AJAX) | Save an issue | **none** |
| `admin/issueitem/returnItem` (AJAX) | Mark an issue returned | **none** |
| `admin/issueitem/delete/{id}` | Delete an issue | **none** (only the button is hidden) |
| `admin/issueitem/getUser` (AJAX) | Staff list by role | **none** |
| `report/inventory` | Inventory reports landing page | none (links gated by `stock_report`, `add_item_report`, `issue_item_report` in `views/reports/_inventory.php`) |
| `report/inventorystock` + `report/getinventorylist` | Stock report | **none** in the controller |
| `report/additem` + `report/getadditemlistbydt` | Add Item (purchase) report | **none** in the controller |
| `report/issueinventory` + `report/getissueinventorylistbydt` | Issue Item report | **none** in the controller |

### 2.4 Controller → model → table mapping

| Controller | Model(s) | Tables |
|---|---|---|
| `admin/Itemcategory` | `itemcategory_model` | `item_category` |
| `admin/Itemstore` | `itemstore_model` | `item_store` |
| `admin/Itemsupplier` | `itemsupplier_model` | `item_supplier` |
| `admin/Item` | `item_model`, `itemcategory_model` | `item`, `item_category`, `item_store`, `item_supplier`, `item_stock`, `item_issue` (availability sub-queries) |
| `admin/Itemstock` | `itemstock_model`, `item_model`, `itemcategory_model`, `itemsupplier_model`, `itemstore_model`, `filetype_model`, library `media_storage` | `item_stock`, `item`, `item_category`, `item_supplier`, `item_store`, `filetypes` **(unverified table name)** |
| `admin/Issueitem` | `itemissue_model`, `item_model`, `itemcategory_model`, `role_model`, `staff_model` | `item_issue`, `item`, `item_category`, `staff`, `staff_roles`, `roles` |
| `Report` (inventory parts) | `itemstock_model`, `itemissue_model`, `item_model` | same as above |

### 2.5 Schema (from `database.sql`)

| Table | Key columns | Notes |
|---|---|---|
| `item_category` | `id`, `item_category` (NN), `description` (NN), `is_active` | — |
| `item_store` | `id`, `item_store` (NN), `code` (NN), `description` (NN) | — |
| `item_supplier` | `id`, `item_supplier`, `phone`, `email`, `address`, `contact_person_name/phone/email`, `description` (all NN) | — |
| `item` | `id`, `item_category_id` (FK CASCADE), `item_store_id` (FK CASCADE), `item_supplier_id` (FK CASCADE), `name`, `unit`, `item_photo`, `description` (NN), `quantity` int **NN, no default**, `date` | `item.quantity`, `item_store_id` and `item_supplier_id` are **not written** by the current UI. Store and supplier are set per stock entry instead. |
| `item_stock` | `id`, `item_id` (FK CASCADE), `supplier_id` (FK CASCADE), `store_id` (FK CASCADE, nullable), `symbol` ('+'), `quantity` int (signed), `purchase_price` float(10,2), `date`, `attachment`, `description` (NN) | One row per purchase or adjustment. |
| `item_issue` | `id`, `issue_type` (role id), `issue_to` (FK staff CASCADE), `issue_by` (staff id), `issue_date`, `return_date`, `item_category_id` (FK), `item_id` (FK CASCADE), `quantity`, `note` (NN), `is_returned` int **default 1** | **Inverted flag: `is_returned = 1` means the item is still issued, and `0` means it has been returned.** |

The connection uses `stricton = FALSE` (`config/database.php:94`). Inserts that omit NOT NULL columns without defaults, such as `item.quantity` or an empty `item_issue.note`, rely on the server's `sql_mode` being non-strict **(unverified per deployment)**.

### 2.6 Business rules

**Stock computation** (`Item_model::getItemAvailable`, `models/Item_model.php:81-89`; the same SQL is in `get()` :68):

```
added_stock = SUM(item_stock.quantity)                                   -- all time, signed
issued      = SUM(item_issue.quantity WHERE is_returned = 1)             -- currently out
available   = added_stock − issued        (clamped to ≥ 0 for display)   -- Item.php:84-89, Report.php:1297-1306
```

- Stock is **not tracked per store**. Availability is computed across all stores.
- Returned issues (`is_returned=0`) no longer count, so returned stock goes back into availability. Consumption as such is not modelled: an item issued and never returned simply stays "issued" forever.
- A stock entry saves `quantity = symbol . quantity` (`controllers/admin/Itemstock.php:48,189`). Choosing "−" stores a negative quantity, which is how write-offs and adjustments are made. No check prevents a negative adjustment from taking `added_stock` below the issued amount. Because `quantity` passes the `numeric` rule, a value like "-5" combined with symbol "+" produces the string "+-5", which MySQL casts unpredictably **(unverified)**.
- `purchase_price` is required and numeric, and is converted with `convertCurrencyFormatToBaseAmount`. It is the price for the entry; the code does not say whether it is per unit or a total. No valuation (FIFO/average) exists.

**Issue rules** (`Issueitem::add`, `controllers/admin/Issueitem.php:46-89`):

- Required fields: role (`account_type`), `issue_to` (staff), `issue_by` (staff chosen from a dropdown, not the logged-in user), `issue_date`, category, item, and `quantity` (integer).
- Over-issue guard: `check_available_quantity` (:91-109) rejects `quantity > available`. Negative or zero quantities are **not rejected**. A negative issue would inflate availability.
- **Race condition**: the check and the insert are separate, with no locking, so concurrent issues can over-issue.
- The check is skipped if `item_category_id` or `item_id` is empty. Those fields are required anyway.
- `return_date` is optional and means the *expected* return date. If it is blank, `""` is stored (it becomes `0000-00-00`, and the list shows it blank).

**Return handling** (`Issueitem::returnItem`, :131-145): this sets `is_returned = 0` and **overwrites `return_date` with today**, so the planned return date is lost. There is no partial return (the whole quantity is returned), no permission check, and no check that the issue is still open. The list shows the "Click to return" link when `is_returned == 1` (:161-165).

**Deletion cascades** (FKs in `database.sql:8188-8207`, all `ON DELETE CASCADE`):

- Deleting a **supplier** or **store** deletes every `item_stock` row that references it, so stock silently drops. It also deletes every `item` row whose `item_supplier_id`/`item_store_id` matches. Those columns are unused in the current UI.
- Deleting a **category** deletes its items, and through them their stock and issues.
- Deleting an **item** deletes its stock and issues.
- Deleting a **staff** member deletes the items issued to them, which makes them look returned.
- None of the delete actions warn about dependents (`models/Itemsupplier_model.php:100`, `Itemstore_model.php:98`, `Itemcategory_model.php:46`).

**Item uniqueness.** `Item_model::valid_check_exists` rejects a duplicate `(name, item_category_id)` (`models/Item_model.php:36-63`). On edit, `id` is read from POST `id`, which the edit form may not send, in which case it defaults to 0. If so, renaming an item to its own current name fails as a "duplicate" **(unverified: depends on the view posting `id`)**.

**Attachments.** Stock attachments go through `media_storage->fileupload` to `uploads/inventory_items/`. They are validated against the global file-type settings in `filetype_model` (extension, MIME and size; `Itemstock.php:108-147`). Edit replaces the old file and deletes it; delete removes it.

### 2.7 Reports (Inventory)

| Report | Source | Filter | Columns / notes |
|---|---|---|---|
| Stock report | `Report::getinventorylist` → `Itemstock_model::get_currentstock` (`models/Itemstock_model.php:102`) | `item_stock.date` in period | "Available Quantity" comes from `getAvailQuantity` (all time, **ignores the period**). "Total Quantity" is `SUM(item_stock.quantity)` within the period. "Total Issued" is `total_not_returned` (`is_returned=1`, all time). The columns mix time bases. |
| Add Item report | `Report::getadditemlistbydt` → `get_ItemByBetweenDate` (:122) | stock `date` in period | Each stock entry with supplier, store, signed qty, price and date. It inner-joins `item_supplier`, so entries without a supplier would be hidden. Supplier is not validated as required on add (`Itemstock.php:27-33`). |
| Issue Item report | `Report::getissueinventorylistbydt` → `Itemissue_model::get_IssueInventoryReport` (`models/Itemissue_model.php:123`) | `issue_date` in period | Item, note, category, issue–return dates, issued to, issued by, qty. Inner joins to `staff_roles` duplicate rows for staff with several roles **(unverified; usually one role)**. |

### 2.8 Quirks and bugs: Inventory

| # | Severity | Finding | Location |
|---|---|---|---|
| Q-I1 | **High** | `item_issue.is_returned` has inverted semantics (1 = issued, 0 = returned), unlike `book_issues`. Any integration or report must respect this. | schema; `Issueitem.php:137,161`; `Item_model.php:68,84` |
| Q-I2 | **High** | SQL injection: GET `item_id` is concatenated in `getItemAvailable`, reachable without privilege through `admin/item/getAvailQuantity`. | `models/Item_model.php:84`; `controllers/admin/Item.php:79-90` |
| Q-I3 | **High** | `Issueitem::create`, `add`, `returnItem`, `delete` and `getUser` have **no permission checks**. With CSRF disabled, any logged-in staff member can issue items, return them or delete issue records. | `controllers/admin/Issueitem.php:30,46,111,118,131` |
| Q-I4 | High | Deleting a supplier, store or category cascades to stock and issue history with no warning, which rewrites historical inventory. | `database.sql:8188-8207` |
| Q-I5 | Medium | Race conditions in the over-issue check, and zero or negative issue quantities are allowed. | `Issueitem.php:54,91-109` |
| Q-I6 | Medium | Adding items or stock needs only `can_view`, because the POST is handled inside `index()`. `can_add` is never checked. | `Item.php:18-47`; `Itemstock.php:19-58` |
| Q-I7 | Medium | Negative stock adjustments ("−") are not checked against the issued quantity, so availability can go negative. It is then shown as 0. | `Itemstock.php:48`; `Item.php:85-89` |
| Q-I8 | Medium | `Item::edit` accepts an `item_photo` upload with **no type validation** and saves it under the client-supplied extension. The edit view has no such field, so this is latent, but a crafted POST by a `can_edit` user could place a script in `uploads/inventory_items/`. The unused `handle_upload` also references an undefined `$error`. | `controllers/admin/Item.php:92-124,162-168` |
| Q-I9 | Low | `Item::download` calls `$this->uri->segment()` without an argument, which is an ArgumentCountError on PHP 8. It is legacy code and unused. | `controllers/admin/Item.php:65` |
| Q-I10 | Low | `Item::edit` calls `item_model->add($data)` twice. This is harmless but writes a duplicate audit log. | `controllers/admin/Item.php:160-161` |
| Q-I11 | Low | `returnItem` overwrites the planned return date with today, so planned-versus-actual is lost. | `Issueitem.php:138` |
| Q-I12 | Low | `Item_model::get($id)` concatenates `$id` from the URI. `permitted_uri_chars` limits the input but includes space, `=` and `()` (`config/config.php:163`). | `models/Item_model.php:71` |
| Q-I13 | Low | The stock report mixes a period-filtered total with all-time available and issued figures. | `controllers/Report.php:1308-1340` |
| Q-I14 | Low | `itemstock/download/{id}` has no permission check, so any staff member can fetch purchase attachments by id. | `Itemstock.php:73-78` |
| Q-I15 | Info | The sidebar permission expression lists `item_category` twice. It is cosmetic. | `database.sql:3886` |
| Q-I16 | Info | Titles such as "Item Categorey", "Edit Fees Master" and the `inventry_staff` spelling are leftovers from copy-paste. | `Itemcategory.php:23`; `Itemstock.php:154`; `models/Staff_model.php:941` |

---

## 3. Cross-module observations

| Topic | Library | Inventory |
|---|---|---|
| Stock source of truth | `books.qty` (edited by hand) minus open issues | `SUM(item_stock.quantity)` minus open issues |
| "Returned" flag | `book_issues.is_returned` = 1 means returned | `item_issue.is_returned` = 1 means **still issued** |
| Over-issue prevention | Yes, in form validation (not atomic) | Yes, in form validation (not atomic; negatives allowed) |
| Per-location stock | No | No (a store is only a label on each entry) |
| Fines / valuation | None | Purchase price stored; no valuation |
| Notifications | None | None |
| Server-side permission gaps | AJAX writes, import, surrender, student-side CRUD | Issue/return/delete, add via view-only |
| Raw SQL concatenation | `Bookissue_model` (availability, report filters) | `Item_model` (availability, get) |

### Suggested remediation priorities (for planning; not implemented)

1. Remove or lock down `user/Book::create/edit/delete` (Q-L1).
2. Parameterise every concatenated SQL value (Q-L2, Q-L3, Q-L4, Q-I2, Q-I12).
3. Add `hasPrivilege` checks to every AJAX and write endpoint, and enable CSRF protection (Q-L5, Q-I3, Q-I6).
4. Change surrender to refuse or archive when books are still out, rather than delete issues (Q-L6). Replace hard cascades with soft deletes or dependency checks (Q-I4).
5. Wrap the availability check and the insert in a transaction with `SELECT … FOR UPDATE` on the parent row (Q-L7, Q-I5).
