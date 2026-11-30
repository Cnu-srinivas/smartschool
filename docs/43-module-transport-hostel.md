# 43 — Transport and Hostel Modules

> Scope: Smart School (QDOCS) on CodeIgniter 3.1.13. This file covers the **Transport** module (routes, vehicles, pickup points, route pickup points, monthly transport fee master, assigning students) and the **Hostel** module (hostels, room types, rooms, assigning students). Fee **collection** (the deposit screens, receipts, online gateways) is covered in the fees module document in `docs/`. This file only describes how transport fees reach the fee ledger.
>
> Audience: developers and functional consultants. All paths are relative to `application/`. Line numbers refer to the code as read for this document. Anything marked **(unverified)** was not confirmed by reading every code path.

---

## 1. Summary

| Module | Purpose | Admin menu (sidebar) | Student/parent panel |
|---|---|---|---|
| Transport | Define routes, vehicles, pickup points (with GPS), a per-route stop list with a **monthly fee**, distance and pickup time; set 12 monthly due dates and fines per session; assign students to a route/vehicle/pickup point and to fee months. | Transport → Fees Master, Pickup Point, Routes, Vehicles, Assign Vehicle, Route Pickup Point, Student Transport Fees | "Transport Routes" page shows the student's route, vehicle and stop list (`user/route`) |
| Hostel | Keep a master list of hostels, room types and rooms (beds, cost per bed). Assign a student to a room on the student admission or edit form. | Hostel → Hostel Rooms, Room Type, Hostel | Hostel room list (`user/hostelroom`) |

Key design facts:

- Transport assignment is **per session**. It is stored on `student_session` in `route_pickup_point_id` and `vehroute_id`. Fee months are stored in `student_transport_fees`, one row per student session and month.
- Hostel assignment is **not per session**. It is stored on `students.hostel_room_id`. `student_session.hostel_room_id` exists in the schema but the code never writes it.
- **No capacity is enforced anywhere.** Vehicle seats, beds per room and hostel intake are only shown for information (see §6.1).
- **Hostel fees are not generated.** `hostel_rooms.cost_per_bed` is informational and appears only in lists and the hostel report. To bill hostel fees, schools must create a normal fee group or fee type in the fees module.

---

## 2. Database tables (from `controllers/install/database.sql`)

| Table | Key columns | Notes |
|---|---|---|
| `transport_route` | id, route_title, no_of_vehicle, note, is_active | `no_of_vehicle` is saved from the form but has no other use. |
| `vehicles` | id, vehicle_no, vehicle_model, vehicle_photo, manufacture_year, registration_number, chasis_number, max_seating_capacity (varchar), driver_name, driver_licence, driver_contact, note | Photo is stored under `uploads/vehicle_photo/`. |
| `vehicle_routes` | id, route_id → transport_route (CASCADE), vehicle_id → vehicles (CASCADE) | Links routes and vehicles (many-to-many). `student_session.vehroute_id` points here. |
| `pickup_point` | id, name, latitude, longitude | Master list of stops. Not tied to a session. |
| `route_pickup_point` | id, session_id, transport_route_id → transport_route (CASCADE), pickup_point_id → pickup_point (CASCADE), fees float(10,2), destination_distance float(10,1), pickup_time time, order_number | Holds the stop list for a route and the **monthly fee** for each stop. |
| `transport_feemaster` | id, session_id → sessions (CASCADE), month varchar (English month name, e.g. "April"), due_date, fine_type ('' / 'percentage' / 'fix'), fine_percentage, fine_amount | One row per month per session. There is no amount column: the amount comes from the pickup point. |
| `student_transport_fees` | id, transport_feemaster_id (CASCADE), student_session_id (CASCADE), route_pickup_point_id (CASCADE), generated_by | One row for each month billed to a student. |
| `student_session` | …, route_pickup_point_id → route_pickup_point (SET NULL), vehroute_id → vehicle_routes (SET NULL), hostel_room_id → hostel_rooms (SET NULL), transport_fees (legacy) | |
| `student_fees_deposite` | …, student_transport_fee_id → student_transport_fees (**ON DELETE CASCADE**) | Payments. Also `student_fees_processing` and `offline_fees_payments` cascade the same way. |
| `hostel` | id, hostel_name, type (Girls/Boys/Combine), address, intake, description, is_active | |
| `room_types` | id, room_type, description | |
| `hostel_rooms` | id, hostel_id → hostel (CASCADE), room_type_id → room_types (CASCADE), room_no, no_of_bed, cost_per_bed, title, description | |
| `students` | …, hostel_room_id (int, **no FK**) | This is the column that is actually used for hostel assignment. |
| `online_admissions` | …, vehroute_id, route_pickup_point_id, hostel_room_id → hostel_rooms (**ON DELETE CASCADE**) | |

### 2.1 Cascade chains to know about

```
transport_route ─┬─► route_pickup_point ─► student_transport_fees ─► student_fees_deposite / _processing / offline_fees_payments
                 └─► vehicle_routes ─► student_session.vehroute_id = NULL
pickup_point ────► route_pickup_point ─► (same chain as above)
vehicles ────────► vehicle_routes ─► student_session.vehroute_id = NULL
transport_feemaster ─► student_transport_fees ─► deposits
hostel ─► hostel_rooms ─┬─► student_session.hostel_room_id = NULL (unused column)
room_types ─► hostel_rooms └─► online_admissions rows DELETED
```

So deleting a route, pickup point, route stop or month row **permanently deletes the transport payment history** linked to it. See §8.

---

## 3. End-to-end transport flow

| Step | Screen / URL | What it writes |
|---|---|---|
| 1. Define routes | `admin/route` | `transport_route` |
| 2. Define pickup points (name, latitude, longitude, map preview) | `admin/pickuppoint` | `pickup_point` |
| 3. Build each route's stop list: pick points, set distance, pickup time and **monthly fee**, then reorder by drag | `admin/pickuppoint/assign` → AJAX `create`, `addmore_point`, `reorder`, `reorder_pointid` | `route_pickup_point` (`session_id` = current session) |
| 4. Define vehicles | `admin/vehicle` | `vehicles` |
| 5. Assign vehicles to a route (one config per route; several vehicles allowed) | `admin/vehroute` | `vehicle_routes` |
| 6. Set the monthly fee master for the **current session**: 12 months starting at the school's `start_month`, each with a due date (required) and an optional fine (fixed or percentage). A "copy first month to all" helper is available. | `admin/transport/feemaster` | `transport_feemaster` |
| 7a. Assign a student on admission or edit: choose Route List (a `vehicle_routes` row), then the pickup point (AJAX `admin/pickuppoint/get_pickupdropdownlist`), then fee months (multi-select) | `student/create`, `student/edit/{id}` (`controllers/Student.php`) | `student_session.vehroute_id`, `.route_pickup_point_id`, `student_transport_fees` |
| 7b. Or change fee months later: Transport → Student Transport Fees, search by class/section, "Assign fees" → month checklist | `admin/pickuppoint/student_fees` → AJAX `student_transport_months`, `add_student_fees` | `student_transport_fees` |
| 8. Collection | Fees module (`studentfee/addfee/...`, `fee_category = "transport"`) | `student_fees_deposite.student_transport_fee_id` |

### 3.1 How a transport fee amount is calculated

- The monthly amount is **`route_pickup_point.fees`, read live** when the fee is displayed or collected. It is joined in `Studentfeemaster_model::getStudentTransportFees` (`models/Studentfeemaster_model.php:1353`) and `Studenttransportfee_model::getTransportFeeMasterByStudentTransportID` (`models/Studenttransportfee_model.php:126`). No amount is copied when the fee is assigned. If the stop's fee is edited, the change applies to **every month already assigned**, including past and partly paid months.
- The due date and fine come from `transport_feemaster`. The fine is added only when `due_date < today`:
  - `views/studentfee/studentAddfee.php:413` uses `is_null(fine_percentage) ? fine_amount : percentageAmount(fees, fine_percentage)`.
  - The same logic is used at `controllers/Studentfee.php:911`.
  - Fine type `''` (none) stores NULL in both columns, so the fine is 0.
- The student fee screen only lists months whose `due_date <= today` (`models/Studentfeemaster_model.php:1353`, `transport_feemaster.due_date <= CURDATE`). **Future months cannot be collected in advance** from this list (unverified whether another screen allows it).
- Whether transport fees appear at all is controlled by the `transport` module status (`module_model->getPermissionByModulename('transport')`, `controllers/Student.php:236`, `controllers/Studentfee.php:397`).

### 3.2 Session scoping

| Item | Session-scoped? | How |
|---|---|---|
| `transport_feemaster` | Yes | `session_id` = current session (`controllers/admin/Transport.php:88,99`) |
| `route_pickup_point` | Partly | `session_id` is written on insert **and overwritten on every update** (`controllers/admin/Pickuppoint.php:273`). Only some reads filter by it: `Pickuppoint_model::route_pickup_point()` (line 171) and `getPickupPointsByvehrouteId()` (line 262). `getPickupPointByRouteID()` (line 194) and `reorder_pickup_point()` (line 269) do not. |
| Student assignment | Yes | Stored on `student_session` |
| Hostel assignment | **No** | Stored on `students` |
| Routes, vehicles, pickup points, hostels, rooms | No | Global masters |

**Promotion does not carry transport forward.** `controllers/admin/Stdtransfer.php:89-107` creates the new `student_session` without `route_pickup_point_id` or `vehroute_id`. Students must be re-assigned to transport in each new session, and a new fee master must be saved for that session.

---

## 4. Features by role

| Role | Transport | Hostel |
|---|---|---|
| Super Admin / Admin (RBAC) | Full CRUD on all masters, fee master, student fee months, reports | Full CRUD on hostels, room types, rooms; assign rooms on the student form; hostel report |
| Class teacher (role 2) | Transport report is limited to their classes and sections via `customlib->get_myClassSection()` (`models/Route_model.php:136-147, 182`) | Hostel report: no class-teacher restriction in `searchHostelDetails` (the restriction exists only in the unused `studentHostelDetails`, `models/Hostelroom_model.php:141`) |
| Accountant / others | Depends on the permission keys granted (below) | Same |
| Student / Parent (`Student_Controller`) | `user/route`: own route, vehicle, driver, stop list with times; the current stop is highlighted | `user/hostelroom`: list of all rooms, with the student's own room highlighted (`views/user/hostelroom/create.php:12`) |

### 4.1 Permission keys (`permission_category`, database.sql lines 2572-2577, 2673-2674, 2752-2755)

| Key | Group | Flags available (view/add/edit/delete) |
|---|---|---|
| `routes` | Transport | 1/1/1/1 |
| `vehicle` | Transport | 1/1/1/1 |
| `assign_vehicle` | Transport | 1/1/1/1 |
| `transport_fees_master` | Transport | 1/0/1/0 |
| `pickup_point` | Transport | 1/1/1/1 |
| `route_pickup_point` | Transport | 1/1/1/1 |
| `student_transport_fees` | Transport | 1/1/1/0 |
| `hostel` | Hostel | 1/1/1/1 |
| `room_type` | Hostel | 1/1/1/1 |
| `hostel_rooms` | Hostel | 1/1/1/1 |
| `transport_report` | Reports | view only |
| `hostel_report` | Reports | view only |

---

## 5. URL / controller reference

"—" means **no permission check in the controller**. Some of these endpoints are protected only because the sidebar hides them.

### 5.1 Transport (admin)

| Controller::method | Purpose | Permission checked |
|---|---|---|
| `admin/route/index` | List and add routes | `routes` can_view |
| `admin/route/create` (POST) | Add route | `routes` can_add |
| `admin/route/edit/{id}` | Edit route | `routes` can_edit |
| `admin/route/delete/{id}` | Delete route (cascades, §2.1) | `routes` can_delete |
| `admin/route/studenttransportdetails` | **Student Transport Report** | — (menu requires `transport_report`) |
| `admin/route/pickup_point` | Legacy list. The view `admin/route/pickup_point` **does not exist**, so this page errors | — |
| `admin/vehicle/index` | Vehicle list | `vehicle` can_view |
| `admin/vehicle/add` (AJAX) | Add vehicle and photo | `vehicle` can_add |
| `admin/vehicle/edit` (AJAX) | Edit vehicle | `vehicle` can_edit |
| `admin/vehicle/delete/{id}` | Delete vehicle and its `vehicle_routes` | `vehicle` can_delete |
| `admin/vehicle/getsinglevehicledata`, `vehicledetails` (AJAX) | Edit form and detail modal | — |
| `admin/vehroute/index` | Assign vehicles to a route (list and add) | `assign_vehicle` can_view (also used for the add POST) |
| `admin/vehroute/edit/{routeId}` | Change the route's vehicles | — |
| `admin/vehroute/delete/{routeId}` | Remove all vehicles from a route | — |
| `admin/pickuppoint/index` | Pickup point master (DataTable) | `pickup_point` can_view |
| `admin/pickuppoint/getpickpointlist` (AJAX) | DataTable feed; the edit/delete buttons depend on `pickup_point` can_edit/can_delete | — |
| `admin/pickuppoint/add_point` (AJAX) | Insert or update a pickup point | — |
| `admin/pickuppoint/delete_point/{id}` | Delete a pickup point (cascades) | — |
| `admin/pickuppoint/pointmap`, `get_pointdata` | Map modal and point JSON | — |
| `admin/pickuppoint/assign` | Route Pickup Point list | `route_pickup_point` can_view |
| `admin/pickuppoint/create` (AJAX) | Save a route's stops, fee, distance and time; delete removed stops | — |
| `admin/pickuppoint/addmore_point` (AJAX) | Render one stop row | — |
| `admin/pickuppoint/delete/{routeId}` | Delete **all** stops of a route, in all sessions | — |
| `admin/pickuppoint/reorder`, `reorder_pointid` (AJAX) | Drag-and-drop stop order | — |
| `admin/pickuppoint/get_assigndetails`, `getpickuppointsbyroute`, `get_pickupdropdownlist`, `get_pickuppointfees/{id}` (AJAX) | Lookups used by forms | — |
| `admin/pickuppoint/student_fees` | Student Transport Fees search | `student_transport_fees` can_view |
| `admin/pickuppoint/student_transport_months` (AJAX) | Month checklist modal | — |
| `admin/pickuppoint/add_student_fees` (AJAX) | Save month selection | — (a user with only view permission can write here, because the view shows the button for can_view) |
| `admin/transport/feemaster` | Fee master for the current session (GET shows, POST saves) | `transport_fees_master` can_view only (also used for the save) |

### 5.2 Hostel (admin)

| Controller::method | Purpose | Permission checked |
|---|---|---|
| `admin/hostel/index`, `create`, `edit/{id}`, `delete/{id}` | Hostel CRUD | `hostel` view/add/edit/delete |
| `admin/roomtype/index`, `create`, `edit/{id}`, `delete/{id}` | Room type CRUD | `room_type` view/add/edit/delete |
| `admin/hostelroom/index`, `create`, `edit/{id}`, `delete/{id}` | Room CRUD (room no, type, beds, cost per bed) | `hostel_rooms` view/add/edit/delete |
| `admin/hostelroom/getRoom?hostel_id=` (AJAX) | Rooms of a hostel for the student form dropdown | — |
| `admin/hostelroom/studenthosteldetails` | **Student Hostel Report** page | — (menu requires `hostel_report`) |
| `admin/hostelroom/searchvalidation` (AJAX) | Validates that class and section are present | — |
| `admin/hostelroom/dthostellist` (AJAX) | Report DataTable feed | — |

### 5.3 Student / parent panel (`Student_Controller`, requires student login only)

| Controller::method | Purpose | Notes |
|---|---|---|
| `user/route/index` | My route, vehicle and stops | Uses `student_model->get()`, `pickuppoint_model->getPickupPointByRouteID` |
| `user/route/getbusdetail` (AJAX) | Vehicle detail by `vehroute_id` | Returns any vehicle's details, including driver contact, for any posted id |
| `user/hostelroom/index` | Room list, own room highlighted | |
| `user/hostel/index` | Hostel list | Loads view `user/hostel/createhostel`, which **does not exist** (`views/user/hostel/` is missing) |
| `user/hostel/create`, `edit/{id}`, `delete/{id}` | **Admin-style write actions with no RBAC** | See bug B1 |
| `user/hostelroom/create`, `edit/{id}`, `delete/{id}` | **Write actions with no RBAC** | See bug B1 |

---

## 6. Controller → model → table mapping

| Controller | Models used | Tables touched |
|---|---|---|
| `admin/Route` | `route_model` | `transport_route`; the report joins `students`, `student_session`, `classes`, `sections`, `route_pickup_point`, `transport_route`, `pickup_point`, `vehicle_routes`, `vehicles` |
| `admin/Vehicle` | `vehicle_model`, `filetype_model`, lib `media_storage` | `vehicles`, `vehicle_routes` (on delete) |
| `admin/Vehroute` | `vehroute_model`, `vehicle_model`, `route_model` | `vehicle_routes` |
| `admin/Pickuppoint` | `pickuppoint_model`, `routepickuppoint_model`, `studenttransportfee_model`, `student_model`, `vehroute_model` | `pickup_point`, `route_pickup_point`, `student_transport_fees`, `transport_feemaster` |
| `admin/Transport` | `transportfee_model`, `routepickuppoint_model` | `transport_feemaster` |
| `Student` (create/edit) | `transportfee_model`, `studenttransportfee_model`, `vehroute_model`, `hostel_model` | `student_session`, `student_transport_fees`, `students.hostel_room_id` |
| `Studentfee` (collection) | `studentfeemaster_model`, `studenttransportfee_model` | `student_fees_deposite` (see the fees doc) |
| `admin/Hostel`, `user/Hostel` | `hostel_model` | `hostel` |
| `admin/Roomtype` | `roomtype_model` | `room_types` |
| `admin/Hostelroom`, `user/Hostelroom` | `hostelroom_model`, `hostel_model`, `roomtype_model` | `hostel_rooms`; the report joins `students`, `student_session`, `classes`, `sections`, `hostel`, `room_types` |
| `user/Route` | `student_model`, `pickuppoint_model`, `vehroute_model` | read only |

### 6.1 Business rules actually enforced

| Rule | Where | Enforced? |
|---|---|---|
| Route title required | `Route.php:37,64` | Yes |
| Vehicle number required; photo type, size and MIME checked against `filetypes` | `Vehicle.php:37-38, 157-195` | Yes |
| Only one vehicle-assignment config per route (`route_exists`) | `Vehroute_model.php:231-259` | Yes. A vehicle can still be on several routes. |
| Pickup point name, latitude and longitude required | `Pickuppoint.php:77-79` | Yes |
| Route stops: point, monthly fee (regex `^[0-9]*(\.[0-9]{0,2})?$`) and time required; no duplicate point on the same route | `Pickuppoint.php:190-251` | Yes. Distance is not validated. |
| Fee master: due date required for all 12 months; fine amount or percentage required and numeric when that fine type is chosen | `Transport.php:44-63` | Yes |
| On the student form, if fee months are chosen then route and pickup point are required | `Student.php:521-525, 1448-1453` | Yes |
| Vehicle seat capacity (`max_seating_capacity`) against students assigned | — | **No.** The column is only shown in views. |
| Route `no_of_vehicle` against vehicles assigned | — | **No** |
| Room beds (`no_of_bed`) against students in the room | — | **No.** Any number of students can be put in one room. |
| Hostel `intake` | — | **No** |
| Hostel type (Girls/Boys/Combine) against student gender | — | **No** |
| Room belongs to the chosen hostel | Client side only (`getRoom` dropdown) | Not checked on the server |

---

## 7. Notifications

- Transport and hostel CRUD send **no** email, SMS or push notifications.
- When a transport fee is collected, the fees module sends the standard fee-submission notification. It builds the details with `studenttransportfee_model->getTransportFeeMasterByStudentTransportID()` and uses the group name "Transport Fees" (`controllers/Studentfee.php:591-598`, `1091-1135`). Details are in the fees doc.
- The fee reminder cron (`controllers/Cron.php::feereminder`) has a transport branch. It uses `getTransportFeesByDueDate($dt, $dt)`, but `$dt` is **hard-coded to `"2022-09-09"`** at `controllers/Cron.php:153` (before-due reminders) and `:222` (after-due reminders) instead of the computed `$date`. As written, transport reminders only find fees due on 2022-09-09, so **transport fee reminders never fire in practice**. The same block computes `due_amount` from `$reminder_value->amount`, which is probably not in that result set (it selects `route_pickup_point.fees`) (unverified).

---

## 8. Reports

| Report | URL | Filters | Data / notes |
|---|---|---|---|
| Student Transport Report | `admin/route/studenttransportdetails` (view `admin/route/studentroutedetails.php`) | Class, section, route, pickup point, vehicle (all optional) | `Route_model::searchTransportDetails` (`models/Route_model.php:133-186`). Uses the current session and active students only. It uses **INNER JOIN** on `vehicle_routes` and `vehicles` (line 175-176), so students with a pickup point but no vehicle (`vehroute_id` NULL) **are left out**. Columns include guardian phones, driver name and contact, fee, distance and pickup time. |
| Student Hostel Report | `admin/hostelroom/studenthosteldetails` + AJAX `dthostellist` | Class and section (required), hostel name (optional) | `Hostelroom_model::searchHostelDetails` (`models/Hostelroom_model.php:159-174`). **No session filter.** It joins `student_session` on class and section only, so a student who was in that class and section in an earlier session is still listed (class and section ids are global) (bug B6). |
| Finance reports (balance and due fees) | `financereports/...` | — | Include transport months through `getStudentTransportFees` (`controllers/Financereports.php:103-109, 179-186, 303-310`). Deposits for a date range: `Studenttransportfee_model::getTransportDepositAmountBetweenDate`. |

Neither report controller checks `transport_report` or `hostel_report`. Only the sidebar does (`database.sql:4043, 4049`).

---

## 9. Quirks and bugs (with citations)

### Security / authorization

| # | Issue | Location |
|---|---|---|
| B1 | **The student and parent panel can create, edit and delete hostels and hostel rooms.** `user/Hostel::create/edit/delete` and `user/Hostelroom::create/edit/delete` run under `Student_Controller` (login check only) and write straight to `hostel` / `hostel_rooms`, with no RBAC. `delete/{id}` works with a plain GET. Deleting a hostel cascades to its rooms and to `online_admissions` rows. | `controllers/user/Hostel.php:28-89`, `controllers/user/Hostelroom.php:33-110`, `core/MY_Controller.php:111-127` |
| B2 | **SQL injection in the hostel report.** `class_id`, `section_id` and `hostel_name` from POST are concatenated into SQL. `dthostellist` has no RBAC and does not require the validation endpoint to be called first. | `models/Hostelroom_model.php:161-167`, `controllers/admin/Hostelroom.php:192-198` |
| B3 | Many transport write endpoints have no permission check: `Vehroute::edit/delete`, `Pickuppoint::add_point/delete_point/create/delete/add_student_fees/reorder*`. Any logged-in admin-panel user can call them. | `Vehroute.php:63-69`; `Pickuppoint.php:73,101,180,294,301,166-178` |
| B4 | Fee master saving and the Assign Vehicle add form are guarded only by `can_view`. The `can_edit` flag for `transport_fees_master` is never checked. | `Transport.php:20`, `Vehroute.php:17` |
| B5 | `user/route/getbusdetail` returns any vehicle's details for any posted `vehrouteid`. The risk is low, but it exposes driver contact details. | `controllers/user/Route.php:29-34` |
| — | Route_model helper SQL concatenates `$student_id` and `$class_id` (unused by these modules, unverified callers). | `models/Route_model.php:190,196` |

### Data loss / integrity

| # | Issue | Location |
|---|---|---|
| D1 | **Changing a student's pickup point deletes their transport payment history.** `Studenttransportfee_model::add` first deletes every row where `route_pickup_point_id != new` (line 22-24). On student edit, `update()` deletes every row not matched for the new pickup point (line 72-74). Because of the `ON DELETE CASCADE` from `student_fees_deposite.student_transport_fee_id` (`database.sql:8477`), the deposits are deleted too. Unticking a paid month in the Student Transport Fees modal does the same. | `models/Studenttransportfee_model.php:22-31, 72-79` |
| D2 | Deleting a route (`Route::delete`), a pickup point (`delete_point`), a route's stops (`Pickuppoint::delete`, or removing a row in `create` via `delete_ides`) or a session cascades to `student_transport_fees` and on to deposits. There is no "in use" check. | `database.sql:8346-8347, 8535-8536, 8598`; `Pickuppoint.php:262-265, 294-306` |
| D3 | Removing or replacing vehicles on a route, or deleting a vehicle, silently sets `student_session.vehroute_id = NULL` for affected students (FK SET NULL). They then drop out of the transport report (see §8). | `Vehroute.php:106-143`, `Vehicle_model.php:37-41`, `database.sql:8512` |
| D4 | The transport fee is **not snapshotted**. Editing a stop's monthly fee re-prices every assigned month, including months already paid or partly paid, so balances can change or go negative. | `models/Studentfeemaster_model.php:1353` |
| D5 | `Pickuppoint::create` writes `session_id = current session` on **updates** as well. Editing a route's stops in a new session moves last session's rows (and the students attached to them) into the new session. Some reads filter by session and others do not (§3.2), so after rollover the Assign screen can show an empty list while edit modals and the student route page show old or duplicate stops (unverified in UI). | `controllers/admin/Pickuppoint.php:271-284`; `models/Pickuppoint_model.php:171, 194, 269` |
| D6 | `students.hostel_room_id` has no foreign key and is set to `0` (not NULL) when empty. Deleting a room leaves dangling ids. The report's INNER JOIN hides those students, and the profile shows a blank room. | `controllers/Student.php:571-572, 1496-1497` |
| D7 | Deleting a hostel room **deletes online admission records** that reference it (`online_admissions_ibfk_3 ... ON DELETE CASCADE`). | `database.sql:8282` |
| D8 | Promotion does not copy the transport assignment (§3.2), and the hostel assignment is not session-scoped. So a room follows the student into every session, while transport does not. | `controllers/admin/Stdtransfer.php:89-107` |

### Functional / code defects

| # | Issue | Location |
|---|---|---|
| F1 | Transport fee reminders use a hard-coded date `2022-09-09`. | `controllers/Cron.php:153, 222` |
| F2 | `Studentfee::deleteTransportFee` and `user/Studentfee::deleteTransportFee` call `studenttransportfee_model->remove()`, which **does not exist**. Calling them causes a fatal error. No view calls them (dead code). | `controllers/Studentfee.php:456-462`, `controllers/user/Studentfee.php:196-202` |
| F3 | Vehicle photo replacement tries to delete the old file from `uploads/school_income` instead of `uploads/vehicle_photo`, so old photos are left behind. Deleting a vehicle never removes its photo. | `controllers/admin/Vehicle.php:126-129, 140-146` |
| F4 | `admin/route/pickup_point` loads a view that does not exist. `user/hostel/index` loads `user/hostel/createhostel`, which also does not exist. | `controllers/admin/Route.php:129-138`, `controllers/user/Hostel.php:24` |
| F5 | The user panel's hostel and hostelroom create/edit render admin layouts and views and redirect to `admin/...` URLs. It looks like a copy of the admin controllers. | `controllers/user/Hostel.php:38-50`, `controllers/user/Hostelroom.php:52-65` |
| F6 | The transport report is missing students who have no vehicle (INNER JOIN). The hostel report is not session-scoped. | `models/Route_model.php:175-176`; `models/Hostelroom_model.php:162-167` |
| F7 | Future transport months are hidden from the collection screen until their due date (`due_date <= today`). This may be intended, but it prevents advance payment (unverified for other screens). | `models/Studentfeemaster_model.php:1353` |
| F8 | `Transportfee_model::add` returns the undefined `$record_id`. `Pickuppoint::add_student_fees` calls `array_filter()` on a POST value that may be null, which raises a TypeError on PHP 8 when there are no prior months. | `models/Transportfee_model.php:32`, `controllers/admin/Pickuppoint.php:108` |
| F9 | `transport_feemaster.month` stores the English month name with no year, so there is exactly one row per month per session. The year comes only from `due_date`. The month list starts at the school's `start_month` (`Customlib::getMonthDropdown`, `libraries/Customlib.php:870-886`). | — |
| F10 | Copy-paste titles, e.g. the transport report sets `title = 'Student Hostel Details'`, and delete methods set `'Fees Master List'`. These are cosmetic only. | `controllers/admin/Route.php:97` |
| F11 | `Pickuppoint_model::reorder()` reuses `add()`, which logs every reorder as an "Update" in the audit log. `route_pickup_point.order_number` is a float. | `models/Pickuppoint_model.php:247-258` |

---

## 10. Hostel flow (summary)

1. Create room types (`admin/roomtype`) and hostels (`admin/hostel`, type Girls/Boys/Combine from `Customlib::getHostaltype`, `libraries/Customlib.php:377-384`).
2. Create rooms (`admin/hostelroom`): hostel, room type, room no, number of beds, cost per bed (converted to the base currency by `convertCurrencyFormatToBaseAmount`).
3. On student admission or edit, if the `hostel` module is active and the school setting `hostel_id` is on (`views/student/studentCreate.php:419-456`, `studentEdit.php:454`), choose a hostel. The room dropdown is filled by `admin/hostelroom/getRoom`. The choice is saved to `students.hostel_room_id` (`controllers/Student.php:565-597, 1488-1526`). Online admission stores it on `online_admissions.hostel_room_id` (`controllers/admin/Onlinestudent.php:163, 209`).
4. There is no check on availability or occupancy, and no hostel fee is generated. `cost_per_bed` is shown in the room list, the student profile and the hostel report only. To charge hostel fees, configure a fee type or group in the fees module and assign it separately.
5. Report: Reports → Hostel (`admin/hostelroom/studenthosteldetails`).

---

## 11. Suggested fixes (for maintainers)

1. Add RBAC checks to every write endpoint in §5 marked "—". Remove or lock down `user/Hostel` and `user/Hostelroom` write methods.
2. Use parameter binding in `Hostelroom_model::searchHostelDetails`.
3. Stop deleting `student_transport_fees` rows that have deposits. Soft-delete them, or block the change while a payment exists.
4. Snapshot the monthly amount into `student_transport_fees` when it is assigned.
5. Replace the hard-coded date in `Cron.php` with `$date`.
6. Add a `session_id` filter to `getPickupPointByRouteID` and `reorder_pickup_point`, and stop overwriting `session_id` on update.
7. Add capacity checks (vehicle seats and room beds) if the business needs them.
