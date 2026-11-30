/**
 * MSW handlers for the student attendance admin pages (apps/backend/app/modules/attendance):
 * settings, types, holidays, the marking sheet, leave, devices and reports.
 */
import { http } from "msw";

import type {
  AttendanceSettings,
  AttendanceType,
  ClassSectionSetting,
  DailySummaryReport,
  Device,
  Holiday,
  LeaveRequest,
  MonthlyRegister,
  PeriodSummaryReport,
  Sheet,
  SheetSaveInput,
  StudentSummaryReport,
  TypeBrief,
} from "@/features/attendance/schemas";

import {
  API,
  apiError,
  body,
  classSection,
  crud,
  currentYear,
  daysFromToday,
  fileResponse,
  idParam,
  isoNow,
  json,
  newId,
  noContent,
  notFound,
  paginate,
  pupils,
  referenceData,
  route,
  scoped,
  today,
  must,
} from "./module-kit";

const ANY = [
  "student_attendance:view",
  "student_attendance:add",
  "student_attendance:edit",
  "attendance_by_date:view",
  "student_leave:view",
  "attendance_report:view",
  "student_attendance_type_report:view",
  "daily_attendance_report:view",
  "student_period_attendance_report:view",
];

const TYPES: [string, string, string, boolean, string, boolean, boolean][] = [
  // code, name, short, counts_as_present, weight, is_holiday, is_system
  ["present", "Present", "P", true, "1.00", false, true],
  ["late", "Late", "L", true, "1.00", false, false],
  ["absent", "Absent", "A", false, "1.00", false, true],
  ["half_day", "Half Day", "F", true, "0.50", false, false],
  ["leave", "Leave", "LV", false, "1.00", false, true],
  ["holiday", "Holiday", "H", false, "1.00", true, true],
];

interface Mark {
  enrollment_id: number;
  date: string;
  period_id: number | null;
  attendance_type_id: number;
  remark: string | null;
}

const state = scoped(() => ({
  settings: {
    attendance_mode: "daily",
    edit_window_days: 7,
    weekly_off_days: [6],
    auto_absent_enabled: true,
  } as AttendanceSettings,
  types: TYPES.map(
    ([code, name, short_code, counts_as_present, present_weight, is_holiday, is_system], i) => ({
      id: 400 + i,
      code,
      name,
      short_code,
      counts_as_present,
      present_weight,
      is_holiday,
      is_system,
      is_active: true,
      sort_order: i,
    }),
  ) as AttendanceType[],
  holidays: [
    {
      id: 450,
      date: daysFromToday(20),
      name: "Founders' Day",
      class_section_id: null,
      class_section_label: null,
    },
  ] as Holiday[],
  sectionSettings: new Map<number, { cutoff_time: string | null; late_after: string | null }>(),
  marks: pupils()
    .filter((p) => p.is_active)
    .map((p, i) => ({
      enrollment_id: p.enrollment_id,
      date: today(),
      period_id: null,
      attendance_type_id: i % 7 === 3 ? 402 : 400,
      remark: null,
    })) as Mark[],
  leaves: pupils()
    .slice(0, 3)
    .map((p, i) => ({
      id: 470 + i,
      enrollment_id: p.enrollment_id,
      student_id: p.id,
      student_name: p.full_name,
      admission_no: p.admission_no,
      class_section_id: p.class_section_id,
      class_section_label: classSection(p.class_section_id)?.label ?? "",
      from_date: daysFromToday(i),
      to_date: daysFromToday(i + 1),
      days: 2,
      reason: "Family function",
      document_file_id: null,
      status: must((["pending", "approved", "rejected"] as const)[i]),
      applied_by_user_id: null,
      reviewed_by_user_id: null,
      reviewed_at: null,
      review_note: null,
      created_at: isoNow(),
    })) as LeaveRequest[],
  devices: [
    {
      id: 480,
      name: "Main gate",
      serial_number: "BIO-0001",
      location: "Gate 1",
      is_active: true,
      last_seen_at: isoNow(),
      created_at: isoNow(),
    },
  ] as Device[],
}));

const briefs = (): TypeBrief[] =>
  state().types.map(({ id, code, name, short_code }) => ({ id, code, name, short_code }));

const roster = (csId: number) => pupils().filter((p) => p.class_section_id === csId && p.is_active);

function sheet(csId: number, date: string, periodId: number | null): Sheet {
  const cs = classSection(csId);
  const s = state();
  const holiday = s.holidays.find(
    (h) => h.date === date && (h.class_section_id === null || h.class_section_id === csId),
  );
  const weekday = (new Date(`${date}T00:00:00Z`).getUTCDay() + 6) % 7;
  const weeklyOff = s.settings.weekly_off_days.includes(weekday);
  const future = date > today();
  return {
    class_section_id: csId,
    class_section_label: cs?.label ?? "",
    date,
    period_id: periodId,
    subject_id: null,
    period_label: null,
    attendance_mode: s.settings.attendance_mode,
    is_holiday: Boolean(holiday),
    holiday_name: holiday?.name ?? null,
    is_weekly_off: weeklyOff,
    can_mark: !holiday && !weeklyOff && !future,
    lock_reason: future ? "future_date" : holiday ? "holiday" : weeklyOff ? "weekly_off" : null,
    rows: roster(csId).map((p) => {
      const mark = s.marks.find(
        (m) => m.enrollment_id === p.enrollment_id && m.date === date && m.period_id === periodId,
      );
      const leave = s.leaves.find(
        (l) =>
          l.enrollment_id === p.enrollment_id &&
          l.status === "approved" &&
          l.from_date <= date &&
          l.to_date >= date,
      );
      return {
        enrollment_id: p.enrollment_id,
        student_id: p.id,
        admission_no: p.admission_no,
        full_name: p.full_name,
        roll_no: p.roll_no,
        attendance_id: mark ? p.enrollment_id * 10 : null,
        attendance_type_id: mark?.attendance_type_id ?? null,
        remark: mark?.remark ?? null,
        in_time: null,
        out_time: null,
        source: mark ? "manual" : null,
        on_leave: Boolean(leave),
        leave_request_id: leave?.id ?? null,
      };
    }),
  };
}

function counts(enrollmentId: number) {
  const s = state();
  const result: Record<string, number> = {};
  let present = 0;
  let working = 0;
  for (const m of s.marks.filter((x) => x.enrollment_id === enrollmentId)) {
    const t = s.types.find((x) => x.id === m.attendance_type_id);
    if (!t) continue;
    result[t.code] = (result[t.code] ?? 0) + 1;
    if (!t.is_holiday) working += 1;
    if (t.counts_as_present) present += Number(t.present_weight);
  }
  const percentage = working ? ((present / working) * 100).toFixed(2) : null;
  return { counts: result, working_days: working, present_days: present.toFixed(2), percentage };
}

const csParam = (url: URL) =>
  Number(url.searchParams.get("class_section_id") ?? must(referenceData().classSections[0]).id);

export const attendanceHandlers = [
  http.get(
    `${API}/attendance/settings`,
    route(ANY, () => json(state().settings)),
  ),
  http.patch(
    `${API}/attendance/settings`,
    route("student_attendance:edit", async ({ request }) => {
      const s = state();
      s.settings = { ...s.settings, ...(await body<Partial<AttendanceSettings>>(request)) };
      return json(s.settings);
    }),
  ),
  http.get(
    `${API}/attendance/class-sections`,
    route(ANY, () => json(referenceData().classSections.map(({ id, label }) => ({ id, label })))),
  ),
  http.get(
    `${API}/attendance/subjects`,
    route(ANY, () => json(referenceData().subjects.map(({ id, name }) => ({ id, label: name })))),
  ),
  http.get(
    `${API}/attendance/class-sections/:id/students`,
    route(ANY, ({ params }) =>
      json(
        roster(idParam(params)).map((p) => ({
          id: p.enrollment_id,
          label: `${p.full_name} (${p.admission_no})`,
        })),
      ),
    ),
  ),
  http.get(
    `${API}/attendance/class-section-settings`,
    route("student_attendance:view", () =>
      json(
        referenceData().classSections.map((cs): ClassSectionSetting => ({
          class_section_id: cs.id,
          class_section_label: cs.label,
          cutoff_time: state().sectionSettings.get(cs.id)?.cutoff_time ?? null,
          late_after: state().sectionSettings.get(cs.id)?.late_after ?? null,
        })),
      ),
    ),
  ),
  http.put(
    `${API}/attendance/class-section-settings/:id`,
    route("student_attendance:edit", async ({ request, params }) => {
      const id = idParam(params);
      const input = await body<{ cutoff_time?: string | null; late_after?: string | null }>(
        request,
      );
      const value = {
        cutoff_time: input.cutoff_time ?? null,
        late_after: input.late_after ?? null,
      };
      state().sectionSettings.set(id, value);
      return json({
        class_section_id: id,
        class_section_label: classSection(id)?.label ?? "",
        ...value,
      });
    }),
  ),
  http.get(
    `${API}/attendance/types`,
    route(ANY, ({ url }) =>
      json(
        state().types.filter((t) => url.searchParams.get("active_only") !== "true" || t.is_active),
      ),
    ),
  ),
  ...crud<AttendanceType>("/attendance/types", () => state().types, {
    perm: {
      view: ANY,
      add: "student_attendance:edit",
      edit: "student_attendance:edit",
      delete: "student_attendance:edit",
    },
    create: (input) => ({
      id: newId(),
      code: String(input.code ?? input.short_code ?? "custom").toLowerCase(),
      name: String(input.name ?? ""),
      short_code: String(input.short_code ?? ""),
      counts_as_present: Boolean(input.counts_as_present),
      present_weight: String(input.present_weight ?? "1.00"),
      is_holiday: Boolean(input.is_holiday),
      is_system: false,
      is_active: input.is_active !== false,
      sort_order: Number(input.sort_order ?? 99),
    }),
  }).slice(2),
  http.get(
    `${API}/attendance/holidays`,
    route("student_attendance:view", ({ url }) =>
      paginate(state().holidays, url, { searchFields: ["name"] }),
    ),
  ),
  http.post(
    `${API}/attendance/holidays`,
    route("student_attendance:edit", async ({ request }) => {
      const input = await body<{ date: string; name: string; class_section_id?: number | null }>(
        request,
      );
      const row: Holiday = {
        id: newId(),
        date: input.date,
        name: input.name,
        class_section_id: input.class_section_id ?? null,
        class_section_label: classSection(input.class_section_id)?.label ?? null,
      };
      state().holidays.push(row);
      return json(row, 201);
    }),
  ),
  http.delete(
    `${API}/attendance/holidays/:id`,
    route("student_attendance:edit", ({ params }) => {
      const s = state();
      s.holidays = s.holidays.filter((h) => h.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${API}/attendance/sheet`,
    route("student_attendance:view", ({ url }) =>
      json(
        sheet(
          csParam(url),
          url.searchParams.get("date") ?? today(),
          Number(url.searchParams.get("period_id")) || null,
        ),
      ),
    ),
  ),
  http.get(
    `${API}/attendance/by-date`,
    route("attendance_by_date:view", ({ url }) => {
      const cs = csParam(url);
      const date = url.searchParams.get("date") ?? today();
      if (url.searchParams.get("format") === "csv") {
        const rows = sheet(cs, date, null).rows.map(
          (r) => `${r.admission_no},${r.full_name},${r.attendance_type_id ?? ""}`,
        );
        return fileResponse(
          "csv",
          `attendance-${date}.csv`,
          ["admission_no,name,type", ...rows].join("\n"),
        );
      }
      return json(sheet(cs, date, Number(url.searchParams.get("period_id")) || null));
    }),
  ),
  http.put(
    `${API}/attendance/sheet`,
    route(["student_attendance:add", "student_attendance:edit"], async ({ request }) => {
      const input = await body<SheetSaveInput>(request);
      const current = sheet(input.class_section_id, input.date, input.period_id ?? null);
      if (!current.can_mark)
        return apiError(409, current.lock_reason ?? "locked", "This date is locked");
      const s = state();
      let created = 0;
      let updated = 0;
      const records = [...input.records];
      if (input.mark_all_type_id) {
        for (const row of current.rows) {
          if (!records.some((r) => r.enrollment_id === row.enrollment_id)) {
            records.push({
              enrollment_id: row.enrollment_id,
              attendance_type_id: input.mark_all_type_id,
            });
          }
        }
      }
      for (const rec of records) {
        const existing = s.marks.find(
          (m) =>
            m.enrollment_id === rec.enrollment_id &&
            m.date === input.date &&
            m.period_id === (input.period_id ?? null),
        );
        if (existing) {
          existing.attendance_type_id = rec.attendance_type_id;
          existing.remark = rec.remark ?? null;
          updated += 1;
        } else {
          s.marks.push({
            enrollment_id: rec.enrollment_id,
            date: input.date,
            period_id: input.period_id ?? null,
            attendance_type_id: rec.attendance_type_id,
            remark: rec.remark ?? null,
          });
          created += 1;
        }
      }
      return json({
        created,
        updated,
        unchanged: 0,
        sheet: sheet(input.class_section_id, input.date, input.period_id ?? null),
      });
    }),
  ),
  http.get(
    `${API}/attendance/leave-requests`,
    route("student_leave:view", ({ url }) =>
      paginate(state().leaves, url, {
        searchFields: ["student_name", "admission_no"],
        filter: (row, q) =>
          (!q.get("status") || row.status === q.get("status")) &&
          (!q.get("class_section_id") ||
            row.class_section_id === Number(q.get("class_section_id"))),
      }),
    ),
  ),
  http.post(
    `${API}/attendance/leave-requests`,
    route("student_leave:add", async ({ request }) => {
      const input = await body<{
        enrollment_id: number;
        from_date: string;
        to_date: string;
        reason: string;
      }>(request);
      const p = pupils().find((x) => x.enrollment_id === input.enrollment_id);
      if (!p) return notFound("Enrollment");
      const row: LeaveRequest = {
        id: newId(),
        enrollment_id: p.enrollment_id,
        student_id: p.id,
        student_name: p.full_name,
        admission_no: p.admission_no,
        class_section_id: p.class_section_id,
        class_section_label: classSection(p.class_section_id)?.label ?? "",
        from_date: input.from_date,
        to_date: input.to_date,
        days: 1,
        reason: input.reason,
        document_file_id: null,
        status: "pending",
        applied_by_user_id: null,
        reviewed_by_user_id: null,
        reviewed_at: null,
        review_note: null,
        created_at: isoNow(),
      };
      state().leaves.unshift(row);
      return json(row, 201);
    }),
  ),
  http.post(
    `${API}/attendance/leave-requests/:id/:action`,
    route("student_leave:edit", async ({ request, params }) => {
      const row = state().leaves.find((l) => l.id === idParam(params));
      if (!row) return notFound("Leave request");
      const { note = null } = await body<{ note?: string | null }>(request);
      row.status = params.action === "approve" ? "approved" : "rejected";
      row.review_note = note;
      row.reviewed_at = isoNow();
      return json(row);
    }),
  ),
  http.delete(
    `${API}/attendance/leave-requests/:id`,
    route("student_leave:delete", ({ params }) => {
      const s = state();
      s.leaves = s.leaves.filter((l) => l.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${API}/attendance/devices`,
    route(["student_attendance:edit", "biometric_attendance_log:view"], ({ url }) =>
      paginate(state().devices, url),
    ),
  ),
  http.post(
    `${API}/attendance/devices`,
    route("student_attendance:edit", async ({ request }) => {
      const input = await body<{ name: string; serial_number?: string; location?: string | null }>(
        request,
      );
      const row: Device = {
        id: newId(),
        name: input.name,
        serial_number: input.serial_number ?? `BIO-${newId()}`,
        location: input.location ?? null,
        is_active: true,
        last_seen_at: null,
        created_at: isoNow(),
      };
      state().devices.push(row);
      return json({ ...row, secret: "mock-device-secret" }, 201);
    }),
  ),
  http.post(
    `${API}/attendance/devices/:id/rotate-secret`,
    route("student_attendance:edit", ({ params }) => {
      const row = state().devices.find((d) => d.id === idParam(params));
      return row ? json({ ...row, secret: "mock-rotated-secret" }) : notFound("Device");
    }),
  ),
  ...crud<Device>("/attendance/devices", () => state().devices, {
    perm: {
      view: "student_attendance:edit",
      edit: "student_attendance:edit",
      delete: "student_attendance:edit",
    },
  }).slice(2),
  http.get(
    `${API}/attendance/biometric-log`,
    route("biometric_attendance_log:view", ({ url }) => paginate([], url)),
  ),
  http.get(
    `${API}/attendance/reports/monthly-register`,
    route("attendance_report:view", ({ url }) => {
      const cs = csParam(url);
      const year = Number(url.searchParams.get("year") ?? new Date().getFullYear());
      const month = Number(url.searchParams.get("month") ?? new Date().getMonth() + 1);
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", `register-${year}-${month}.csv`);
      const daysInMonth = new Date(year, month, 0).getDate();
      const days = Array.from({ length: daysInMonth }, (_, i) => {
        const date = `${year}-${String(month).padStart(2, "0")}-${String(i + 1).padStart(2, "0")}`;
        return {
          date,
          is_holiday: false,
          is_weekly_off: new Date(`${date}T00:00:00Z`).getUTCDay() === 0,
          holiday_name: null,
        };
      });
      const report: MonthlyRegister = {
        class_section_id: cs,
        class_section_label: classSection(cs)?.label ?? "",
        year,
        month,
        days,
        types: briefs(),
        rows: roster(cs).map((p) => {
          const c = counts(p.enrollment_id);
          return {
            enrollment_id: p.enrollment_id,
            student_id: p.id,
            admission_no: p.admission_no,
            full_name: p.full_name,
            roll_no: p.roll_no,
            ...c,
            marks: days.map((d) => {
              const m = state().marks.find(
                (x) => x.enrollment_id === p.enrollment_id && x.date === d.date,
              );
              return m
                ? (state().types.find((t) => t.id === m.attendance_type_id)?.short_code ?? null)
                : null;
            }),
          };
        }),
      };
      return json(report);
    }),
  ),
  http.get(
    `${API}/attendance/reports/student-summary`,
    route("student_attendance_type_report:view", ({ url }) => {
      const cs = csParam(url);
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "student-summary.csv");
      const report: StudentSummaryReport = {
        class_section_id: cs,
        class_section_label: classSection(cs)?.label ?? "",
        date_from: url.searchParams.get("date_from") ?? currentYear().start_date,
        date_to: url.searchParams.get("date_to") ?? today(),
        types: briefs(),
        rows: roster(cs).map((p) => ({
          enrollment_id: p.enrollment_id,
          student_id: p.id,
          admission_no: p.admission_no,
          full_name: p.full_name,
          roll_no: p.roll_no,
          ...counts(p.enrollment_id),
        })),
      };
      return json(report);
    }),
  ),
  http.get(
    `${API}/attendance/reports/daily-summary`,
    route("daily_attendance_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv") return fileResponse("csv", "daily-summary.csv");
      const date = url.searchParams.get("date") ?? today();
      const rows = referenceData().classSections.map((cs) => {
        const sh = sheet(cs.id, date, null);
        const marked = sh.rows.filter((r) => r.attendance_type_id !== null);
        const present = marked.filter(
          (r) => state().types.find((t) => t.id === r.attendance_type_id)?.counts_as_present,
        ).length;
        return {
          class_section_id: cs.id,
          class_section_label: cs.label,
          enrolled: sh.rows.length,
          marked: marked.length,
          not_marked: sh.rows.length - marked.length,
          present,
          absent: marked.length - present,
          counts: {},
          percentage: marked.length ? ((present / marked.length) * 100).toFixed(2) : null,
        };
      });
      const enrolled = rows.reduce((a, r) => a + r.enrolled, 0);
      const present = rows.reduce((a, r) => a + r.present, 0);
      const report: DailySummaryReport = {
        date,
        types: briefs(),
        rows,
        total_enrolled: enrolled,
        total_present: present,
        total_absent: rows.reduce((a, r) => a + r.absent, 0),
        percentage: enrolled ? ((present / enrolled) * 100).toFixed(2) : null,
      };
      return json(report);
    }),
  ),
  http.get(
    `${API}/attendance/reports/period-summary`,
    route("student_period_attendance_report:view", ({ url }) => {
      const cs = csParam(url);
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "period-summary.csv");
      const report: PeriodSummaryReport = {
        class_section_id: cs,
        class_section_label: classSection(cs)?.label ?? "",
        date_from: url.searchParams.get("date_from") ?? currentYear().start_date,
        date_to: url.searchParams.get("date_to") ?? today(),
        types: briefs(),
        rows: [],
      };
      return json(report);
    }),
  ),
];
