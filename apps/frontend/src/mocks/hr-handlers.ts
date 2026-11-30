/**
 * MSW handlers for the human resource admin pages (apps/backend/app/modules/hr): staff,
 * departments/designations, staff attendance, leave, payroll and HR reports. Staff rows are
 * derived from the mock staff accounts (staff id = account.staff_id).
 */
import { http } from "msw";

import type {
  AttendanceEntryInput,
  AttendanceGrid,
  AttendanceType,
  HrSettings,
  LeaveBalances,
  LeaveRequest,
  LeaveType,
  Master,
  PayrollPreview,
  PayrollPreviewItem,
  PayslipDetail,
  Staff,
  StaffListItem,
} from "@/features/hr/schemas";

import { db, roleOf } from "./db";
import {
  API,
  apiError,
  body,
  crud,
  currentYear,
  daysFromToday,
  fileResponse,
  idParam,
  isoNow,
  json,
  money,
  newId,
  noContent,
  notFound,
  paginate,
  route,
  scoped,
  today,
  must,
} from "./module-kit";

const ATTENDANCE_TYPES: [string, string, AttendanceType["category"]][] = [
  ["Present", "P", "present"],
  ["Late", "L", "late"],
  ["Absent", "A", "absent"],
  ["Half Day", "F", "half_day"],
  ["Holiday", "H", "holiday"],
  ["On Leave", "LV", "leave"],
];

interface Mark {
  staff_id: number;
  date: string;
  attendance_type_id: number;
  remark: string | null;
}

const state = scoped(() => {
  const departments: Master[] = [
    { id: 2301, name: "Academics", is_active: true, staff_count: 0 },
    { id: 2302, name: "Administration", is_active: true, staff_count: 0 },
  ];
  const designations: Master[] = [
    { id: 2351, name: "Teacher", is_active: true, staff_count: 0 },
    { id: 2352, name: "Accountant", is_active: true, staff_count: 0 },
  ];
  const staff: Staff[] = db.accounts
    .filter((a) => a.user_type === "staff" && a.staff_id !== null)
    .map((a, i) => {
      const role = roleOf(a);
      const [first, ...rest] = a.full_name.split(" ");
      const dept = must(departments[i % 2]);
      const desig = must(designations[i % 2]);
      return {
        id: must(a.staff_id),
        employee_id: `EMP${String(a.staff_id).padStart(4, "0")}`,
        first_name: first ?? a.full_name,
        last_name: rest.join(" ") || null,
        full_name: a.full_name,
        email: a.email,
        phone: `+1555020${String(i).padStart(2, "0")}`,
        gender: i % 2 ? "male" : "female",
        department: { id: dept.id, name: dept.name, is_active: true },
        designation: { id: desig.id, name: desig.name, is_active: true },
        date_of_joining: "2022-06-01",
        contract_type: "permanent",
        photo_file_id: null,
        is_active: a.is_active,
        role: role ? { id: role.id, name: role.name, is_superadmin: role.is_superadmin } : null,
        user_id: a.id,
        father_name: null,
        mother_name: null,
        date_of_birth: "1988-04-12",
        marital_status: "not_specified",
        emergency_phone: null,
        current_address: null,
        permanent_address: null,
        department_id: dept.id,
        designation_id: desig.id,
        qualification: null,
        work_experience: null,
        date_of_leaving: null,
        work_shift: null,
        work_location: null,
        basic_salary: money(3000 + i * 150),
        epf_no: null,
        bank_account_name: null,
        bank_account_no: null,
        bank_name: null,
        bank_branch: null,
        bank_ifsc: null,
        social_links: {},
        note: null,
        custom_fields: {},
        created_at: isoNow(),
        updated_at: isoNow(),
        account: {
          user_id: a.id,
          username: a.username,
          email: a.email,
          is_active: a.is_active,
          role: role ? { id: role.id, name: role.name, is_superadmin: role.is_superadmin } : null,
          last_login_at: a.last_login_at,
        },
        last_status_change: null,
      } satisfies Staff;
    });
  const types: AttendanceType[] = ATTENDANCE_TYPES.map(([name, code, category], i) => ({
    id: 2401 + i,
    name,
    code,
    category,
    is_active: true,
    sort_order: i,
  }));
  const marks: Mark[] = staff
    .filter((s) => s.is_active)
    .map((s, i) => ({
      staff_id: s.id,
      date: today(),
      attendance_type_id: i % 6 === 2 ? 2403 : 2401,
      remark: null,
    }));
  const leaveTypes: LeaveType[] = [
    { id: 2451, name: "Casual Leave", is_paid: true, is_active: true },
    { id: 2452, name: "Sick Leave", is_paid: true, is_active: true },
    { id: 2453, name: "Leave Without Pay", is_paid: false, is_active: true },
  ];
  const requests: LeaveRequest[] = staff.slice(1, 4).map((s, i) => ({
    id: 2501 + i,
    staff_id: s.id,
    staff_name: s.full_name,
    employee_id: s.employee_id,
    leave_type_id: must(leaveTypes[i % 2]).id,
    leave_type_name: must(leaveTypes[i % 2]).name,
    is_paid: true,
    academic_year_id: currentYear().id,
    start_date: daysFromToday(i * 3),
    end_date: daysFromToday(i * 3 + 1),
    days: "2.0",
    reason: "Personal",
    status: must((["pending", "approved", "rejected"] as const)[i]),
    decision_note: null,
    decided_by_id: null,
    decided_at: null,
    applied_by_id: null,
    attachment_file_id: null,
    created_at: isoNow(),
  }));
  const settings: HrSettings = {
    weekend_days: [5, 6],
    payroll_tax_percent: "0.00",
    employee_id_prefix: "EMP",
    leave_notification_email: null,
    salary_expense_head_id: null,
  };
  const payslips: PayslipDetail[] = [];
  return {
    departments,
    designations,
    staff,
    types,
    marks,
    leaveTypes,
    requests,
    settings,
    payslips,
  };
});

const staffById = (id: number) => state().staff.find((s) => s.id === id);

function listItem(s: Staff): StaffListItem {
  const {
    id,
    employee_id,
    first_name,
    last_name,
    full_name,
    email,
    phone,
    gender,
    department,
    designation,
    date_of_joining,
    contract_type,
    photo_file_id,
    is_active,
    role,
    user_id,
  } = s;
  return {
    id,
    employee_id,
    first_name,
    last_name,
    full_name,
    email,
    phone,
    gender,
    department,
    designation,
    date_of_joining,
    contract_type,
    photo_file_id,
    is_active,
    role,
    user_id,
  };
}

function withCounts(kind: "departments" | "designations"): Master[] {
  const s = state();
  const key = kind === "departments" ? "department_id" : "designation_id";
  return s[kind].map((m) => ({ ...m, staff_count: s.staff.filter((x) => x[key] === m.id).length }));
}

function preview(year: number, month: number): PayrollPreview {
  const s = state();
  const items: PayrollPreviewItem[] = s.staff
    .filter((x) => x.is_active)
    .map((x) => {
      const basic = Number(x.basic_salary);
      const allowance = Math.round(basic * 0.1 * 100) / 100;
      const gross = basic + allowance;
      const existing = s.payslips.find(
        (p) => p.staff_id === x.id && p.year === year && p.month === month,
      );
      return {
        staff_id: x.id,
        employee_id: x.employee_id,
        staff_name: x.full_name,
        department: x.department?.name ?? null,
        designation: x.designation?.name ?? null,
        existing_payslip_id: existing?.id ?? null,
        existing_status: existing?.status ?? null,
        warnings: [],
        basic: money(basic),
        total_earnings: money(allowance),
        gross: money(gross),
        working_days: 22,
        lwp_days: "0.0",
        lwp_deduction: "0.00",
        total_other_deductions: "0.00",
        tax_percent: s.settings.payroll_tax_percent,
        tax: "0.00",
        total_deductions: "0.00",
        net: money(gross),
        lines: [
          {
            name: "House allowance",
            kind: "earning",
            calc_type: "percent_of_basic",
            rate: "10.00",
            amount: money(allowance),
          },
        ],
      };
    });
  const total = (f: (i: PayrollPreviewItem) => string) =>
    money(items.reduce((a, i) => a + Number(f(i)), 0));
  return {
    year,
    month,
    items,
    total_gross: total((i) => i.gross),
    total_deductions: total((i) => i.total_deductions),
    total_net: total((i) => i.net),
  };
}

function balances(staffId: number): LeaveBalances {
  const s = state();
  return {
    staff_id: staffId,
    academic_year_id: currentYear().id,
    balances: s.leaveTypes.map((t) => {
      const used = s.requests
        .filter(
          (r) => r.staff_id === staffId && r.leave_type_id === t.id && r.status === "approved",
        )
        .reduce((a, r) => a + Number(r.days), 0);
      const allocated = t.is_paid ? 12 : 0;
      return {
        leave_type_id: t.id,
        leave_type_name: t.name,
        is_paid: t.is_paid,
        allocated: allocated.toFixed(1),
        used: used.toFixed(1),
        pending: "0.0",
        available: (allocated - used).toFixed(1),
        source: t.is_paid ? "role" : "none",
      };
    }),
  };
}

function workingDays(start: string, end: string): number {
  let n = 0;
  const weekend = state().settings.weekend_days;
  for (
    let d = new Date(`${start}T00:00:00Z`);
    d <= new Date(`${end}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + 1)
  ) {
    if (!weekend.includes((d.getUTCDay() + 6) % 7)) n += 1;
  }
  return n;
}

const masterHandlers = (["departments", "designations"] as const).flatMap((kind) => {
  const key = kind === "departments" ? "department" : "designation";
  return [
    http.get(
      `${API}/${kind}`,
      route([`${key}:view`, "staff:view"], ({ url }) =>
        paginate(withCounts(kind), url, { searchFields: ["name"] }),
      ),
    ),
    ...crud<Master>(`/${kind}`, () => state()[kind], {
      perm: {
        view: `${key}:view`,
        add: `${key}:add`,
        edit: `${key}:edit`,
        delete: `${key}:delete`,
      },
      create: (input) => ({
        id: newId(),
        name: String(input.name ?? ""),
        is_active: input.is_active !== false,
        staff_count: 0,
      }),
    }).slice(1),
  ];
});

export const hrHandlers = [
  http.get(
    `${API}/hr/settings`,
    route(null, () => json(state().settings)),
  ),
  http.put(
    `${API}/hr/settings`,
    route("general_setting:edit", async ({ request }) => {
      const s = state();
      s.settings = { ...s.settings, ...(await body<Partial<HrSettings>>(request)) };
      return json(s.settings);
    }),
  ),
  ...masterHandlers,
  http.get(
    `${API}/staff`,
    route("staff:view", ({ url }) =>
      paginate(
        state()
          .staff.filter((s) => s.is_active)
          .map(listItem),
        url,
        {
          searchFields: ["full_name", "employee_id", "email", "phone"],
          filter: (row, q) =>
            (!q.get("department_id") || row.department?.id === Number(q.get("department_id"))) &&
            (!q.get("designation_id") || row.designation?.id === Number(q.get("designation_id"))) &&
            (!q.get("role_id") || row.role?.id === Number(q.get("role_id"))),
        },
      ),
    ),
  ),
  http.get(
    `${API}/staff/disabled`,
    route("disable_staff:view", ({ url }) =>
      paginate(
        state()
          .staff.filter((s) => !s.is_active)
          .map((s) => ({ ...listItem(s), disabled_on: today(), disable_reason: "Resigned" })),
        url,
        { searchFields: ["full_name", "employee_id"] },
      ),
    ),
  ),
  http.get(
    `${API}/staff/me`,
    route(null, ({ account }) => {
      const s = account.staff_id ? staffById(account.staff_id) : undefined;
      return s
        ? json(s)
        : apiError(404, "not_found", "Your account is not linked to a staff record");
    }),
  ),
  http.get(
    `${API}/staff/import/template`,
    route("staff:add", () =>
      fileResponse("csv", "staff-import-template.csv", "employee_id,first_name,last_name,email\n"),
    ),
  ),
  http.get(
    `${API}/staff/:id`,
    route("staff:view", ({ params }) => {
      const s = staffById(idParam(params));
      return s ? json(s) : notFound("Staff member");
    }),
  ),
  http.patch(
    `${API}/staff/:id`,
    route("staff:edit", async ({ request, params }) => {
      const s = staffById(idParam(params));
      if (!s) return notFound("Staff member");
      Object.assign(s, await body(request));
      return json(s);
    }),
  ),
  http.post(
    `${API}/staff/:id/:action`,
    route(["disable_staff:edit", "staff:edit"], ({ params }) => {
      const s = staffById(idParam(params));
      if (!s) return notFound("Staff member");
      if (params.action === "disable") s.is_active = false;
      if (params.action === "enable") s.is_active = true;
      return json(s);
    }),
  ),
  http.get(
    `${API}/staff/:id/documents`,
    route("staff:view", () => json([])),
  ),
  http.get(
    `${API}/staff/:id/timeline`,
    route(null, () => json([])),
  ),
  http.get(
    `${API}/staff/:id/salary-structure`,
    route("staff_payroll:view", ({ params }) => {
      const s = staffById(idParam(params));
      if (!s) return notFound("Staff member");
      return json({
        staff_id: s.id,
        basic_salary: s.basic_salary,
        components: [
          {
            id: 2601,
            name: "House allowance",
            kind: "earning",
            calc_type: "percent_of_basic",
            value: "10.00",
            sort_order: 0,
          },
        ],
      });
    }),
  ),
  http.put(
    `${API}/staff/:id/salary-structure`,
    route("staff_payroll:edit", async ({ request, params }) => {
      const input = await body<{ basic_salary?: string; components?: unknown[] }>(request);
      const s = staffById(idParam(params));
      if (!s) return notFound("Staff member");
      if (input.basic_salary) s.basic_salary = input.basic_salary;
      return json({
        staff_id: s.id,
        basic_salary: s.basic_salary,
        components: input.components ?? [],
      });
    }),
  ),
  http.get(
    `${API}/staff-attendance-types`,
    route(["staff_attendance:view", "staff_attendance_report:view"], () => json(state().types)),
  ),
  http.get(
    `${API}/staff-attendance/report`,
    route("staff_attendance_report:view", ({ url }) => {
      const year = Number(url.searchParams.get("year") ?? new Date().getFullYear());
      const month = Number(url.searchParams.get("month") ?? new Date().getMonth() + 1);
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", `staff-attendance-${year}-${month}.csv`);
      const s = state();
      return json({
        year,
        month,
        days_in_month: new Date(year, month, 0).getDate(),
        types: s.types,
        rows: s.staff
          .filter((x) => x.is_active)
          .map((x) => {
            const days: Record<string, string> = {};
            const counts: Record<string, number> = {};
            for (const m of s.marks.filter((mk) => mk.staff_id === x.id)) {
              const d = new Date(`${m.date}T00:00:00Z`);
              if (d.getUTCFullYear() !== year || d.getUTCMonth() + 1 !== month) continue;
              const t = s.types.find((ty) => ty.id === m.attendance_type_id);
              if (!t) continue;
              days[String(d.getUTCDate())] = t.code;
              counts[t.code] = (counts[t.code] ?? 0) + 1;
            }
            return {
              staff_id: x.id,
              employee_id: x.employee_id,
              full_name: x.full_name,
              department: x.department?.name ?? null,
              days,
              counts,
            };
          }),
      });
    }),
  ),
  http.get(
    `${API}/staff-attendance`,
    route("staff_attendance:view", ({ url }) => {
      const s = state();
      const date = url.searchParams.get("date") ?? today();
      const weekday = (new Date(`${date}T00:00:00Z`).getUTCDay() + 6) % 7;
      const grid: AttendanceGrid = {
        date,
        is_weekend: s.settings.weekend_days.includes(weekday),
        already_marked: s.marks.some((m) => m.date === date),
        types: s.types,
        rows: s.staff
          .filter((x) => x.is_active)
          .map((x) => {
            const m = s.marks.find((mk) => mk.staff_id === x.id && mk.date === date);
            return {
              staff_id: x.id,
              employee_id: x.employee_id,
              full_name: x.full_name,
              department: x.department?.name ?? null,
              designation: x.designation?.name ?? null,
              role: x.role?.name ?? null,
              attendance_id: m ? x.id * 10 : null,
              attendance_type_id: m?.attendance_type_id ?? null,
              in_time: null,
              out_time: null,
              remark: m?.remark ?? null,
              on_leave: s.requests.some(
                (r) =>
                  r.staff_id === x.id &&
                  r.status === "approved" &&
                  r.start_date <= date &&
                  r.end_date >= date,
              ),
            };
          }),
      };
      return json(grid);
    }),
  ),
  http.put(
    `${API}/staff-attendance`,
    route("staff_attendance:add", async ({ request }) => {
      const { date, entries = [] } = await body<{ date: string; entries?: AttendanceEntryInput[] }>(
        request,
      );
      const s = state();
      let created = 0;
      let updated = 0;
      for (const e of entries) {
        const m = s.marks.find((mk) => mk.staff_id === e.staff_id && mk.date === date);
        if (m) {
          m.attendance_type_id = e.attendance_type_id;
          updated += 1;
        } else {
          s.marks.push({
            staff_id: e.staff_id,
            date,
            attendance_type_id: e.attendance_type_id,
            remark: e.remark ?? null,
          });
          created += 1;
        }
      }
      return json({ created, updated });
    }),
  ),
  http.get(
    `${API}/leave-types`,
    route(["leave_type:view", "staff_leave_request:view", "staff_leave_approval:view"], ({ url }) =>
      json(
        state().leaveTypes.filter(
          (t) => url.searchParams.get("active_only") !== "true" || t.is_active,
        ),
      ),
    ),
  ),
  ...crud<LeaveType>("/leave-types", () => state().leaveTypes, {
    perm: {
      view: "leave_type:view",
      add: "leave_type:add",
      edit: "leave_type:edit",
      delete: "leave_type:delete",
    },
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      is_paid: input.is_paid !== false,
      is_active: input.is_active !== false,
    }),
  }).slice(2),
  http.get(
    `${API}/leave-allocations`,
    route("leave_type:view", () => json([])),
  ),
  http.put(
    `${API}/leave-allocations`,
    route("leave_type:edit", () => json([])),
  ),
  http.get(
    `${API}/leave-balances/mine`,
    route("staff_leave_request:view", ({ account }) =>
      account.staff_id
        ? json(balances(account.staff_id))
        : apiError(422, "no_staff_record", "Your account is not linked to a staff record"),
    ),
  ),
  http.get(
    `${API}/leave-balances`,
    route("staff_leave_approval:view", ({ url }) =>
      json(balances(Number(url.searchParams.get("staff_id") ?? 0))),
    ),
  ),
  http.get(
    `${API}/leave-requests/working-days`,
    route(["staff_leave_request:view", "staff_leave_approval:view"], ({ url }) => {
      const start = url.searchParams.get("start_date") ?? today();
      const end = url.searchParams.get("end_date") ?? start;
      return json({
        start_date: start,
        end_date: end,
        days: workingDays(start, end),
        weekend_days: state().settings.weekend_days,
        holidays_applied: true,
        holidays: [],
      });
    }),
  ),
  http.get(
    `${API}/leave-requests/mine`,
    route("staff_leave_request:view", ({ url, account }) =>
      paginate(
        state().requests.filter((r) => r.staff_id === account.staff_id),
        url,
      ),
    ),
  ),
  http.post(
    `${API}/leave-requests/mine/:id/cancel`,
    route("staff_leave_request:add", ({ params }) => {
      const r = state().requests.find((x) => x.id === idParam(params));
      if (!r) return notFound("Leave request");
      r.status = "cancelled";
      return json(r);
    }),
  ),
  http.post(
    `${API}/leave-requests/mine`,
    route("staff_leave_request:add", async ({ request, account }) => {
      const input = await body<{
        leave_type_id: number;
        start_date: string;
        end_date: string;
        reason?: string;
      }>(request);
      const s = state();
      const me = account.staff_id ? staffById(account.staff_id) : undefined;
      if (!me)
        return apiError(422, "no_staff_record", "Your account is not linked to a staff record");
      const type = s.leaveTypes.find((t) => t.id === input.leave_type_id);
      const row: LeaveRequest = {
        id: newId(),
        staff_id: me.id,
        staff_name: me.full_name,
        employee_id: me.employee_id,
        leave_type_id: input.leave_type_id,
        leave_type_name: type?.name ?? "",
        is_paid: type?.is_paid ?? true,
        academic_year_id: currentYear().id,
        start_date: input.start_date,
        end_date: input.end_date,
        days: workingDays(input.start_date, input.end_date).toFixed(1),
        reason: input.reason ?? null,
        status: "pending",
        decision_note: null,
        decided_by_id: null,
        decided_at: null,
        applied_by_id: account.id,
        attachment_file_id: null,
        created_at: isoNow(),
      };
      s.requests.unshift(row);
      return json(row, 201);
    }),
  ),
  http.get(
    `${API}/leave-requests`,
    route("staff_leave_approval:view", ({ url }) =>
      paginate(state().requests, url, {
        searchFields: ["staff_name", "employee_id"],
        filter: (row, q) =>
          (!q.get("status") || row.status === q.get("status")) &&
          (!q.get("staff_id") || row.staff_id === Number(q.get("staff_id"))),
      }),
    ),
  ),
  http.post(
    `${API}/leave-requests/:id/:action`,
    route("staff_leave_approval:edit", async ({ request, params, account }) => {
      const r = state().requests.find((x) => x.id === idParam(params));
      if (!r) return notFound("Leave request");
      const { note = null } = await body<{ note?: string | null }>(request);
      r.status = params.action === "approve" ? "approved" : "rejected";
      Object.assign(r, { decision_note: note, decided_by_id: account.id, decided_at: isoNow() });
      return json(r);
    }),
  ),
  http.delete(
    `${API}/leave-requests/:id`,
    route("staff_leave_approval:delete", ({ params }) => {
      const s = state();
      s.requests = s.requests.filter((r) => r.id !== idParam(params));
      return noContent();
    }),
  ),
  http.post(
    `${API}/payroll/preview`,
    route("staff_payroll:view", async ({ request }) => {
      const { year, month } = await body<{ year: number; month: number }>(request);
      return json(preview(year, month));
    }),
  ),
  http.post(
    `${API}/payroll/generate`,
    route("staff_payroll:add", async ({ request }) => {
      const {
        year,
        month,
        staff_ids = [],
      } = await body<{ year: number; month: number; staff_ids?: number[] }>(request);
      const s = state();
      const created: number[] = [];
      const skipped: { staff_id: number; reason: string }[] = [];
      for (const item of preview(year, month).items.filter((i) => staff_ids.includes(i.staff_id))) {
        if (item.existing_payslip_id) {
          skipped.push({ staff_id: item.staff_id, reason: `exists_${item.existing_status}` });
          continue;
        }
        const staff = must(staffById(item.staff_id));
        const {
          staff_name,
          employee_id,
          lines,
          existing_payslip_id: _e,
          existing_status: _s,
          warnings: _w,
          department: _d,
          designation,
          staff_id,
          ...amounts
        } = item;
        const slip: PayslipDetail = {
          ...amounts,
          id: newId(),
          staff_id,
          year,
          month,
          status: "draft",
          staff_name,
          employee_id,
          department_id: staff.department_id,
          department_name: staff.department?.name ?? null,
          designation_name: designation,
          finalized_at: null,
          paid_on: null,
          payment_method: null,
          payment_reference: null,
          payment_note: null,
          expense_id: null,
          created_at: isoNow(),
          lines,
        };
        s.payslips.push(slip);
        created.push(slip.id);
      }
      return json({ created, regenerated: [], skipped });
    }),
  ),
  http.get(
    `${API}/payslips`,
    route("staff_payroll:view", ({ url }) =>
      paginate(state().payslips, url, {
        searchFields: ["staff_name", "employee_id"],
        filter: (row, q) =>
          (!q.get("year") || row.year === Number(q.get("year"))) &&
          (!q.get("month") || row.month === Number(q.get("month"))) &&
          (!q.get("status") || row.status === q.get("status")),
      }),
    ),
  ),
  http.get(
    `${API}/payslips/mine`,
    route(null, ({ url, account }) =>
      paginate(
        state().payslips.filter((p) => p.staff_id === account.staff_id && p.status !== "draft"),
        url,
      ),
    ),
  ),
  http.post(
    `${API}/payslips/bulk-finalize`,
    route("staff_payroll:edit", async ({ request }) => {
      const { ids = [] } = await body<{ ids?: number[] }>(request);
      const done: number[] = [];
      for (const slip of state().payslips.filter(
        (p) => ids.includes(p.id) && p.status === "draft",
      )) {
        slip.status = "finalized";
        slip.finalized_at = isoNow();
        done.push(slip.id);
      }
      return json({ done, skipped: [] });
    }),
  ),
  http.get(
    `${API}/payslips/:id/pdf`,
    route("staff_payroll:view", ({ params }) => {
      const slip = state().payslips.find((p) => p.id === idParam(params));
      return slip
        ? fileResponse("pdf", `payslip-${slip.employee_id}-${slip.year}-${slip.month}.pdf`)
        : notFound("Payslip");
    }),
  ),
  http.get(
    `${API}/payslips/:id`,
    route("staff_payroll:view", ({ params }) => {
      const slip = state().payslips.find((p) => p.id === idParam(params));
      return slip ? json(slip) : notFound("Payslip");
    }),
  ),
  http.post(
    `${API}/payslips/:id/:action`,
    route(["staff_payroll:edit", "staff_payroll:delete"], async ({ request, params }) => {
      const slip = state().payslips.find((p) => p.id === idParam(params));
      if (!slip) return notFound("Payslip");
      if (params.action === "finalize" && slip.status === "draft") {
        Object.assign(slip, { status: "finalized", finalized_at: isoNow() });
      } else if (params.action === "pay" && slip.status === "finalized") {
        const input = await body<{
          payment_method: PayslipDetail["payment_method"];
          paid_on: string;
          reference?: string;
          note?: string;
        }>(request);
        Object.assign(slip, {
          status: "paid",
          paid_on: input.paid_on,
          payment_method: input.payment_method,
          payment_reference: input.reference ?? null,
          payment_note: input.note ?? null,
          expense_id: newId(),
        });
      } else if (params.action === "revert") {
        if (slip.status === "paid")
          Object.assign(slip, {
            status: "finalized",
            paid_on: null,
            payment_method: null,
            expense_id: null,
          });
        else if (slip.status === "finalized")
          Object.assign(slip, { status: "draft", finalized_at: null });
        else return apiError(409, "invalid_status", "A draft payslip cannot be reverted");
      } else {
        return apiError(
          409,
          "invalid_status",
          "This action is not allowed in the payslip's status",
        );
      }
      return json(slip);
    }),
  ),
  http.delete(
    `${API}/payslips/:id`,
    route("staff_payroll:delete", ({ params }) => {
      const s = state();
      s.payslips = s.payslips.filter((p) => p.id !== idParam(params) || p.status !== "draft");
      return noContent();
    }),
  ),
  http.get(
    `${API}/hr/reports/staff`,
    route("staff_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv") return fileResponse("csv", "staff-report.csv");
      const rows = state().staff.map((s) => ({
        staff_id: s.id,
        employee_id: s.employee_id,
        full_name: s.full_name,
        email: s.email,
        phone: s.phone,
        gender: s.gender,
        department: s.department?.name ?? null,
        designation: s.designation?.name ?? null,
        role: s.role?.name ?? null,
        date_of_joining: s.date_of_joining,
        contract_type: s.contract_type,
        basic_salary: s.basic_salary,
        is_active: s.is_active,
        leave_allocations: {},
      }));
      return json({ total: rows.length, rows });
    }),
  ),
  http.get(
    `${API}/hr/reports/payroll`,
    route("payroll_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "payroll-report.csv");
      const slips = state().payslips.filter((p) => p.status !== "draft");
      const sum = (f: (p: PayslipDetail) => string) =>
        money(slips.reduce((a, p) => a + Number(f(p)), 0));
      return json({
        rows: slips.map((p) => ({
          payslip_id: p.id,
          staff_id: p.staff_id,
          employee_id: p.employee_id,
          staff_name: p.staff_name,
          department: p.department_name,
          year: p.year,
          month: p.month,
          status: p.status,
          gross: p.gross,
          total_deductions: p.total_deductions,
          tax: p.tax,
          net: p.net,
          paid_on: p.paid_on,
          payment_method: p.payment_method,
        })),
        by_department: [],
        total_gross: sum((p) => p.gross),
        total_deductions: sum((p) => p.total_deductions),
        total_net: sum((p) => p.net),
      });
    }),
  ),
];
