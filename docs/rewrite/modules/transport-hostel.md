# Transport and hostel (module report, phase 4)

Backend packages: `apps/backend/app/modules/transport`, `apps/backend/app/modules/hostel`.
Frontend: `apps/frontend/src/features/{transport,hostel}`, plus the admin and portal routes listed below.
Mocks: `src/mocks/transport-hostel-handlers.ts`.
Tests:
- backend: `tests/modules/transport` (41 tests) and `tests/modules/hostel` (12 tests);
- frontend: `features/transport/transport.test.tsx` and `features/hostel/hostel.test.tsx` (10 Vitest tests).

Legacy reference: `docs/43-module-transport-hostel.md`. None of its bugs B1–B6, D1–D8 or F1–F11 are ported (see §5).

## 1. Tables

All 16 tables are in the coordinator's revision `20261020_5b81d3d6b87d_phase4_modules`; nothing was added after it. Every FK is `ON DELETE RESTRICT`.

| Table | Purpose / key constraints |
|---|---|
| `transport_vehicles` | vehicle_no (unique lower, non-deleted), model, year, registration/chassis no., `capacity > 0`, driver name/licence/phone, note, is_active, soft delete |
| `transport_vehicle_documents` | vehicle → `files` (validated uploads), title, soft delete |
| `transport_routes` | title (unique lower, non-deleted), description, is_active, soft delete |
| `transport_pickup_points` | name (unique lower), address, latitude/longitude `Numeric(9,6)` (range CHECKs, both or neither), soft delete |
| `transport_route_stops` | route × pickup point (unique), stop_order > 0, pickup/drop time, distance_km ≥ 0 |
| `transport_route_vehicles` | academic year × route × vehicle (unique) |
| `transport_fee_months` | academic year × month (first day, CHECK) unique, due_date, `fine_rule` JSONB (fees `FineRule`) |
| `transport_pickup_point_fees` | academic year × pickup point (unique), monthly `amount > 0` `Numeric(12,2)` |
| `transport_assignments` | student, enrollment, year, route, pickup point, vehicle?, start/end date, status `active/changed/cancelled` (CHECK: active ⇔ no end date), note, created/ended by. Partial unique index: one open row per enrollment. Never deleted. |
| `transport_fee_lines` | (enrollment, month) unique → `fee_invoice_lines.id` (unique), assignment, pickup point, amount snapshot |
| `hostels` | name (unique lower), kind `boys/girls/mixed`, address, intake (info), warden → `staff`, phone, description, is_active, soft delete |
| `hostel_room_types` | name (unique lower), description, soft delete |
| `hostel_rooms` | hostel, room type, room_no (unique per hostel, lower), floor, `beds > 0`, `cost_per_bed ≥ 0`, is_active, soft delete |
| `hostel_allocations` | student, enrollment, year, room, bed label, start/end date, status `active/vacated/transferred` (same CHECKs as transport), one open row per enrollment. Never deleted. |
| `hostel_fee_periods` | academic year × start_date (unique), label, due_date, fine_rule |
| `hostel_fee_lines` | (enrollment, period_start) unique → `fee_invoice_lines.id` (unique), allocation, room, amount snapshot |

## 2. Endpoints (all under `/api/v1`)

Every mutation is audited; lists return `Page[T]`. The academic year comes from `X-Academic-Year` or `?academic_year_id=`, defaulting to the current year. Permissions are in brackets; "picker" lists accept any of the listed view keys so other screens can fill their selects.

**Transport**
- `GET/POST /transport/vehicles`, `GET/PATCH/DELETE /transport/vehicles/{id}` [`vehicle`; list also `assign_vehicle:view`, `student_transport_fees:view`, `transport_report:view`]
  - DELETE is refused while the vehicle is on a route or used by an assignment.
  - Lowering the capacity below the students on board gives 409 `capacity_below_assigned`.
- `GET/POST /transport/vehicles/{id}/documents`, `GET …/documents/{doc}/url` (signed URL), `DELETE …/documents/{doc}` [`vehicle:view` / `vehicle:edit`]
- `GET/POST /transport/routes`, `GET/PATCH/DELETE /transport/routes/{id}` [`route`; picker list]. DELETE is refused while the route has stops, vehicles or assignments.
- `GET/POST /transport/pickup-points`, `GET/PATCH/DELETE /transport/pickup-points/{id}` [`pickup_point`; picker list, `?route_id=`]
- `GET /transport/route-stops?route_id=` [`route_pickup_point:view` + pickers], `POST /transport/routes/{id}/stops` [add], `PUT /transport/routes/{id}/stops/order` [edit], `PATCH/DELETE /transport/route-stops/{id}` [edit/delete]. A stop that students use now or later cannot be removed.
- `GET/POST /transport/route-vehicles`, `DELETE /transport/route-vehicles/{id}` [`assign_vehicle`], per academic year
- `GET /transport/fee-master` [`transport_fees_master:view`]; `PUT /transport/fee-master/schedule` and `PUT /transport/fee-master/pickup-point-fees` [`transport_fees_master:edit`]
- `GET /transport/students` (enrolled students with current transport and fee totals; `class_section_id`, `route_id`, `assigned`), `GET /transport/students/{id}` (history + fee lines), `GET /transport/assignments?status=current|ended|all` [`student_transport_fees:view`]
- `POST /transport/assignments` [`student_transport_fees:add`]
- `POST /transport/assignments/{id}/change`, `POST /transport/assignments/{id}/cancel`, `POST /transport/fees/generate` [`student_transport_fees:edit`]
- `GET /transport/reports/students` (Page, or `?format=csv` of every row) and `GET /transport/reports/summary?group_by=route|pickup_point|vehicle` (`as_of`, CSV) [`transport_report:view`]
- `GET /portal/students/{sid}/transport` [portal user; `transport` module + `transport_routes` panel feature (403 `feature_disabled`); ownership (404)]

**Hostel**
- `GET/POST /hostel/hostels`, `GET/PATCH/DELETE /hostel/hostels/{id}` [`hostel`; list also `hostel_room:view`, `hostel_report:view`]. DELETE is refused while the hostel has rooms.
- `GET /hostel/warden-options` [`hostel:add` or `hostel:edit`] (staff picker)
- `GET/POST /hostel/room-types`, `GET/PATCH/DELETE /hostel/room-types/{id}` [`room_type`; list also `hostel_room:view`]
- `GET/POST /hostel/rooms` (`hostel_id`, `room_type_id`, `available=true`), `GET/PATCH/DELETE /hostel/rooms/{id}` [`hostel_room`; list also `hostel_report:view`]
  - Fewer beds than allocated gives 409 `beds_below_allocated`.
  - Moving a room that has allocation history to another hostel gives 409 `room_in_use`.
  - A room with allocation history cannot be deleted.
- `GET /hostel/students`, `GET /hostel/students/{id}`, `GET /hostel/allocations` [`hostel_room:view`]
- `POST /hostel/allocations` [`hostel_room:add`]
- `POST /hostel/allocations/{id}/transfer`, `POST /hostel/allocations/{id}/vacate`, `POST /hostel/fees/generate` [`hostel_room:edit`]
- `GET /hostel/fee-schedule` [`hostel:view`], `PUT /hostel/fee-schedule` [`hostel:edit`]
- `GET /hostel/reports/occupancy?group_by=hostel|room` and `GET /hostel/reports/students` (JSON or CSV, `as_of`) [`hostel_report:view`]
- `GET /portal/students/{sid}/hostel` [portal user; `hostel` module + `hostel_rooms` feature; ownership]

## 3. Business rules

**Assignments and allocations**
- One per student per academic year at a time. The student must be enrolled, with an active enrollment. History is kept and rows are never deleted.
- A change of route, stop or vehicle (transport) or a room transfer (hostel) closes the current row the day before the effective date (status `changed` / `transferred`) and opens a new one.
- Stopping transport takes the first day without transport (end = that date − 1). Vacating a bed takes the last day in the room. Ending a row on its start date voids it: it is never active.
- The pickup point must be a stop of the route. The vehicle (optional) must serve the route in that year.
- **Capacity is enforced.** Students on a vehicle cannot exceed its seats, and students in a room cannot exceed its beds. Every row still running on or after the start date counts. The vehicle or room row is locked (`FOR UPDATE`) during the check.
- A boys' or girls' hostel only takes students of that gender, when the gender is recorded (422 `hostel_gender_mismatch`).
- Concurrent changes for the same enrollment are serialised with an advisory lock.

**Billing period rule (transport and hostel)**
- A period is billed to the row active on its first day.
- If no row was active then, it is billed to the first row that starts during the period.
- So a change mid-month bills that month once, at the old stop, and a student who joins mid-month pays for that month.
- Transport periods are the year's scheduled months. Hostel periods run from each `start_date` to the day before the next one (or the year end), so they can be months or terms.

**Amounts**
- Transport: the pickup point's monthly fee for the year. A point with no fee is reported in `missing_fee_points` and is not billed.
- Hostel: the room's `cost_per_bed` for each period. A room at 0 is reported in `unpriced_rooms` and is not billed.
- Lines are snapshots on a fees invoice. Editing the fee master, schedule or room price never re-prices a line by itself.

**Paid lines are never changed or deleted (the rule asked for)**
- Assign, change, cancel, transfer and vacate re-sync that student's lines straight away.
- Untouched lines for affected periods are re-priced in place, created, or deleted.
- A line is *locked* if it has any payment allocation (even one later reversed), a discount, a posted fine, or a carry-forward. Locked lines are never modified or deleted.
- If a change would alter the amount of a locked line, or remove one, for a period on or after the effective date, the whole request is refused with **409 `paid_lines_affected`**. `details.months` (transport) or `details.periods` (hostel) list those periods, and nothing is written.
  - The fix is to choose a later effective date, or to reverse the payment first.
- When only the vehicle changes and the fee stays the same, the paid line is just re-pointed to the new row (tested).
- **Generate** (`POST …/fees/generate`) is the explicit re-sync after editing the master or schedule. It applies changes to untouched lines only, and counts lines it kept because money is on them as `kept_locked`.
- If staff cancel the transport or hostel invoice from the fees screens, its lines become `void`. The next sync bills those periods again on a new invoice, because the assignment is the source of truth. To stop billing, stop the transport or vacate the bed.
- Tests cover:
  - re-pricing unpaid future months;
  - refusal when a paid future month would change;
  - a later effective date being accepted;
  - a paid month kept on cancel;
  - void invoices;
  - `generate` with locked lines;
  - the same rules for hostel terms.

**Reports**
- These are as of a date in the year (default today, clamped to the year).
- Students without a vehicle are included (legacy dropped them), and the hostel report is scoped to the academic year (legacy was not).
- CSV cells are protected against formula injection.

**Portal**
- Shows only the caller's own (or linked child's) data for the current year.
- Transport: the route, the student's stop and times, the monthly fee, the stop list of the route (public data) and the vehicle/driver contact. These are the student's own vehicle, or the route's vehicles when none is set.
- Hostel: hostel, room, type, floor, bed, beds, **roommates as a count only**, cost per bed and the warden's name.

## 4. Fees integration (edit outside my packages)

**Additive public API in `apps/backend/app/modules/fees/service.py`.** It adds imports and a new section at the end; no existing signature changed.
- `EXTERNAL_SOURCES = {"transport": "Transport fees", "hostel": "Hostel fees"}`.
- `ExternalLine(description, amount, due_date, fine_rule, line_id=None)` and `ExternalLineState` (money fields, `locked`, `status` paid/partial/unpaid/void).
- `external_line_states(db, line_ids)` returns a fresh state per line.
- `sync_external_lines(db, actor, *, enrollment_id, source, lines, remove_line_ids)`:
  - creates or updates lines on the enrollment's source invoice and deletes untouched ones;
  - locks the lines `FOR UPDATE`, takes an advisory lock per (source, enrollment), and validates that the lines belong to that enrollment's external invoice (422 `unknown_lines`);
  - raises 409 `line_locked` if a line has money on it;
  - deletes the reminder-log rows of lines it deletes, and cancels the invoice once it is empty;
  - is audited (`fee_invoice` / `external_sync`). It does not commit; the caller commits.

**How the lines are tagged.**
- There is one external invoice per enrollment and source: `fee_structure_id IS NULL`, `kind = regular`, `fee_group` = "Transport fees" / "Hostel fees", title the same.
- Every line has the fee type with code `transport` / `hostel`.
- The fee group and fee type are created on first use and reused afterwards.
- So collection, receipts, discounts, fines, online payments, reminders (`fee_due_reminder`) and finance reports (group by fee type) work unchanged.

**Notifications.** `transport_assigned` and `hostel_allocated` hooks call `notify_safely` after the commit.
- They are idempotent per row and send to the student and guardians.
- They are no-ops until the platform owner registers these events.
- A test registers the event and checks that the email is sent.

## 5. Ported vs changed vs legacy

**Ported**
- Vehicles with driver details and documents.
- Routes, pickup points (GPS), the ordered stop list with times and distance, and vehicles per route.
- Monthly transport fee master with due dates and fines.
- Assigning students to a route, stop and vehicle.
- Hostels (type, address, intake), room types, rooms (beds, cost per bed) and student rooms.
- Transport and hostel reports.
- Portal "Transport Routes" and "Hostel Rooms".

**Changed / fixed**
- **Security**
  - Every endpoint is RBAC-checked (B3, B4); there are no portal write endpoints (B1).
  - Queries are parameterised (B2).
  - The portal vehicle lookup is ownership-checked (B5).
- **Fees**
  - A pickup-point change never deletes payments (D1).
  - Nothing cascades: deletes are refused while in use (D2, D7).
  - Assignments are history rows instead of SET NULL (D3).
  - Fees are snapshots (D4), and the fee is per pickup point and year, so there is no session overwrite (D5).
  - Transport fee reminders go through the fees job, with no hard-coded date (F1).
  - Future months can be paid in advance.
- **Hostel**
  - Rooms are per-year allocations with an FK (D6, D8).
  - Beds and vehicle seats are enforced (legacy §6.1).
  - Hostel gender is checked.
  - Hostel fees can now be billed (legacy never billed them).
- **Reports**: no-vehicle students are included and the hostel report is year-scoped (F6).
- **Promotion** still does not copy transport or rooms (as legacy); the new year's assignment is made explicitly.

## 6. Frontend

**Admin routes** (all flipped to `ready` in `navigation.ts`):
- `/admin/transport/{vehicles,routes,pickup-points,route-pickup-points,route-vehicles,fees,student-fees}`
- `/admin/hostel` (hostels + fee schedule tab), `/admin/hostel/room-types`, `/admin/hostel/rooms` (rooms + students/allocations tab)
- `/admin/reports/transport`, `/admin/reports/hostel`

**Portal**: `/portal/transport` and `/portal/hostel` (flipped to `ready` in `portal-navigation.ts`).

**Pages**
- Every page has loading, empty and error states, toasts, `<Can>` gating, next-intl strings (namespaces `transport` and `hostel`) and logical CSS.
- CSV downloads use `api.download`.
- A 409 `paid_lines_affected` shows a toast listing the months or periods.

## 7. Remaining gaps

- **Manual run:** I did not test in a browser. The API was started on port 8111 for a smoke check (health, OpenAPI, 401 on an unauthenticated request) and then stopped. Behaviour is covered by 53 backend API tests and the Vitest/MSW page tests.
- **Fee master UI:** it applies one fine rule to every month. The API stores one per month.
- **Hostel fees:** there is no separate permission key; the schedule uses `hostel:view/edit` and generation uses `hostel_room:edit`.
- **Map:** coordinates link to OpenStreetMap; there is no embedded map (no new dependency).
- **Pending online checkout:** a line with a pending online checkout (a `payment_intent_lines` row) can still be re-priced, because only deletion is blocked by the FK. Fees can't query payments' table without a cycle.
- **Legacy data migration** of `student_transport_fees` and `students.hostel_room_id` (migration owner, see `migration.md` §7).

## 8. Requests

1. **Communications events** `transport_assigned` (variables: student_name, admission_no, class_section, route, pickup_point, pickup_time, drop_time, vehicle_no, driver_name, driver_phone, start_date) and `hostel_allocated` (student_name, admission_no, class_section, hostel, room_no, floor, start_date). The hooks are already wired.
2. **Validation message** `validation.invalid_time`. Time inputs fall back to `invalid_number`.
3. **Optional:** a `hostel_fees` permission key if schools want hostel billing separate from room management.
