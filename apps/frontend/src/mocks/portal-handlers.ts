/**
 * MSW handlers for the student / parent portal (/portal/*, /notifications). Mirrors the
 * backend ownership rules: a student sees only themself, a parent only their linked
 * children (anything else is 404); staff get 403. State lives per mock db instance, so
 * `resetMockDb()` (after every test) also resets the portal data.
 */
import { http, HttpResponse, delay } from "msw";

import { env } from "@/lib/env";
import type {
  Checkout,
  CheckoutStart,
  ExamScheduleRow,
  FeePayment,
  Invoice,
  LeaveFormValues,
  LeaveRequest,
  Notice,
  OfflineSubmission,
  PortalExamResult,
  PortalExamSummary,
  PortalNotification,
  PortalProfile,
  PortalTimetableEntry,
} from "@/features/portal/schemas";

import { db, tokens, type MockAccount, type MockDb } from "./db";

const API = env.NEXT_PUBLIC_API_URL;
const LATENCY_MS = env.NEXT_PUBLIC_API_MOCKING === "enabled" ? 150 : 0;

/* ------------------------------------ helpers ------------------------------------ */

function error(status: number, code: string, message: string) {
  return HttpResponse.json({ error: { code, message, details: null } }, { status });
}

function account(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

function ownedIds(user: MockAccount): number[] {
  if (user.user_type === "student") return user.student_id ? [user.student_id] : [];
  if (user.user_type === "parent") return user.children.map((c) => c.student_id);
  return [];
}

type Ctx = { request: Request; params: Record<string, string>; user: MockAccount; url: URL };

/** Portal user + (when the route has :sid) ownership of that student. */
function portal(
  handler: (ctx: Ctx & { sid: number }) => Response | Promise<Response>,
  { allowStaff = false }: { allowStaff?: boolean } = {},
) {
  return async ({
    request,
    params,
  }: {
    request: Request;
    params: Record<string, string | readonly string[] | undefined>;
  }) => {
    await delay(LATENCY_MS);
    const user = account(request);
    if (!user) return error(401, "unauthorized", "Authentication required");
    if (user.user_type === "staff" && !allowStaff)
      return error(403, "permission_denied", "Portal only");
    const flat = Object.fromEntries(
      Object.entries(params).map(([k, v]) => [k, Array.isArray(v) ? String(v[0]) : String(v)]),
    );
    const sid = Number(flat.sid ?? 0);
    if (flat.sid !== undefined && !ownedIds(user).includes(sid)) {
      return error(404, "not_found", "Student not found");
    }
    return handler({ request, params: flat, user, url: new URL(request.url), sid });
  };
}

function page<T>(rows: T[], url: URL) {
  const pageNo = Math.max(1, Number(url.searchParams.get("page") ?? 1));
  const size = Math.max(1, Number(url.searchParams.get("size") ?? 20));
  return {
    items: rows.slice((pageNo - 1) * size, pageNo * size),
    total: rows.length,
    page: pageNo,
    size,
  };
}

function pdf(filename: string) {
  return new HttpResponse("%PDF-1.4\n%mock\n", {
    headers: {
      "Content-Type": "application/pdf",
      "Content-Disposition": `attachment; filename="${filename}"`,
    },
  });
}

const iso = (d: Date) => d.toISOString().slice(0, 10);
const addDays = (days: number) => {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return iso(d);
};
const nowIso = () => new Date().toISOString();
const cents = (v: string) => Math.round(Number(v) * 100);
const money = (c: number) => (c / 100).toFixed(2);

/* ------------------------------------- state ------------------------------------- */

interface Kid {
  id: number;
  first: string;
  last: string;
  admission_no: string;
  class_section_label: string;
  roll_no: string;
  gender: string;
}

const KIDS: Kid[] = [
  { id: 101, first: "Aisha", last: "Khan", admission_no: "ADM-0101", class_section_label: "Class 8 - A", roll_no: "4", gender: "female" },
  { id: 102, first: "Layla", last: "Haddad", admission_no: "ADM-0102", class_section_label: "Class 5 - A", roll_no: "7", gender: "female" },
  { id: 103, first: "Karim", last: "Haddad", admission_no: "ADM-0103", class_section_label: "Class 2 - B", roll_no: "12", gender: "male" },
]; // prettier-ignore

interface PortalState {
  nextId: number;
  invoices: Map<number, Invoice[]>;
  payments: FeePayment[];
  offline: OfflineSubmission[];
  leaves: LeaveRequest[];
  uploads: Map<number, { id: number; name: string; owner: number }>;
  checkouts: Map<string, Checkout & { student_id: number; owner: number; idempotency_key: string }>;
  notices: Notice[];
  readNotices: Set<string>;
  notifications: (PortalNotification & { user_id: number })[];
}

const states = new WeakMap<MockDb, PortalState>();

function kidName(id: number) {
  const kid = KIDS.find((k) => k.id === id);
  return kid ? `${kid.first} ${kid.last}` : `Student ${id}`;
}

function makeInvoices(studentId: number, seed: number): Invoice[] {
  const lines = [
    { description: "Tuition fee – Term 1", amount: "1200.00", paid: "1200.00", due: addDays(-40) },
    { description: "Tuition fee – Term 2", amount: "1200.00", paid: "0.00", due: addDays(-5) },
    { description: "Transport fee", amount: "300.00", paid: "100.00", due: addDays(20) },
    { description: "Activity fee", amount: "150.00", paid: "0.00", due: addDays(45) },
  ];
  const invoiceId = 7000 + seed;
  const built = lines.map((line, i) => {
    const balance = cents(line.amount) - cents(line.paid);
    const overdue = balance > 0 && line.due < iso(new Date());
    return {
      id: invoiceId * 10 + i,
      invoice_id: invoiceId,
      kind: "fee" as const,
      fee_type_id: i + 1,
      parent_line_id: null,
      description: line.description,
      amount: line.amount,
      discount_amount: "0.00",
      paid_amount: line.paid,
      carried_forward_amount: "0.00",
      balance: money(balance),
      due_date: line.due,
      accrued_fine: overdue ? "25.00" : "0.00",
      is_overdue: overdue,
    };
  });
  return [
    {
      id: invoiceId,
      invoice_no: `INV-2026-${String(invoiceId).padStart(5, "0")}`,
      student_id: studentId,
      academic_year_id: 1,
      kind: "structure",
      status: "active" as const,
      title: "Annual fees 2026-27",
      total_amount: "2850.00",
      total_discount: "0.00",
      total_paid: "0.00",
      total_balance: "0.00",
      total_accrued_fine: "0.00",
      lines: built,
      created_at: nowIso(),
    },
  ].map(recompute);
}

function recompute(invoice: Invoice): Invoice {
  const sum = (key: "amount" | "paid_amount" | "balance" | "accrued_fine") =>
    money(invoice.lines.reduce((acc, l) => acc + cents(l[key]), 0));
  return {
    ...invoice,
    total_amount: sum("amount"),
    total_paid: sum("paid_amount"),
    total_balance: sum("balance"),
    total_accrued_fine: sum("accrued_fine"),
  };
}

function createState(): PortalState {
  const state: PortalState = {
    nextId: 50_000,
    invoices: new Map(KIDS.map((k, i) => [k.id, makeInvoices(k.id, i + 1)])),
    payments: KIDS.map((k, i) => ({
      id: 9000 + i,
      receipt_no: `RC-${1000 + i}`,
      student_id: k.id,
      amount: "1300.00",
      currency: "USD",
      method: "cash",
      source: "counter",
      status: "completed",
      reference: null,
      paid_at: new Date(Date.now() - 30 * 86_400_000).toISOString(),
      provider: null,
      allocations: [
        { id: 1, invoice_line_id: 0, amount: "1200.00", description: "Tuition fee – Term 1" },
        { id: 2, invoice_line_id: 0, amount: "100.00", description: "Transport fee" },
      ],
      created_at: nowIso(),
    })),
    offline: [],
    leaves: [
      {
        id: 801,
        enrollment_id: 5002,
        student_id: 102,
        student_name: "Layla Haddad",
        admission_no: "ADM-0102",
        class_section_id: 1,
        class_section_label: "Class 5 - A",
        from_date: addDays(-12),
        to_date: addDays(-11),
        days: 2,
        reason: "Family wedding",
        document_file_id: null,
        status: "approved",
        applied_by_user_id: 5,
        reviewed_by_user_id: 1,
        reviewed_at: nowIso(),
        review_note: "Approved",
        created_at: new Date(Date.now() - 20 * 86_400_000).toISOString(),
      },
    ],
    uploads: new Map(),
    checkouts: new Map(),
    notices: [
      {
        id: 601,
        title: "Parent–teacher meeting",
        body_html:
          "<p>The parent–teacher meeting takes place on <strong>Saturday</strong> from 9:00 to 12:00.</p>",
        publish_date: addDays(-2),
        expiry_date: addDays(14),
        attachments: [
          {
            file_id: 1,
            name: "schedule.pdf",
            content_type: "application/pdf",
            size_bytes: 20480,
            url: `${API}/files/signed/1?expires=0&signature=mock`,
          },
        ],
        created_by_name: "Principal",
        is_read: false,
        created_at: nowIso(),
      },
      {
        id: 602,
        title: "Sports day",
        body_html: "<p>Sports day is next Friday. Wear the house T-shirt.</p>",
        publish_date: addDays(-9),
        expiry_date: null,
        attachments: [],
        created_by_name: "Sports department",
        is_read: false,
        created_at: nowIso(),
      },
    ],
    readNotices: new Set(),
    notifications: [4, 5].flatMap((userId) => [
      {
        id: userId * 100 + 1,
        user_id: userId,
        title: "Exam results published",
        body: "Mid-term results are available.",
        link: "/portal/exams",
        event_key: "exam_result_published",
        read_at: null,
        created_at: new Date(Date.now() - 3_600_000).toISOString(),
      },
      {
        id: userId * 100 + 2,
        user_id: userId,
        title: "Fee reminder",
        body: "Term 2 tuition is due.",
        link: "/portal/fees",
        event_key: "fee_due_reminder",
        read_at: null,
        created_at: new Date(Date.now() - 86_400_000).toISOString(),
      },
    ]),
  };
  return state;
}

/*
 * In-page mock mode (next dev / Playwright) loses JS memory on full navigations, e.g. the
 * redirect back from the "provider". Fee state and checkouts are kept in sessionStorage there.
 */
const PERSIST_KEY = "msw.portal_state";
const persist = env.NEXT_PUBLIC_API_MOCKING === "enabled" && typeof window !== "undefined";

interface Persisted {
  nextId: number;
  invoices: [number, Invoice[]][];
  payments: FeePayment[];
  offline: OfflineSubmission[];
  checkouts: [string, PortalState["checkouts"] extends Map<string, infer V> ? V : never][];
}

function load(state: PortalState): PortalState {
  if (!persist) return state;
  try {
    const raw = window.sessionStorage.getItem(PERSIST_KEY);
    if (!raw) return state;
    const saved = JSON.parse(raw) as Persisted;
    return {
      ...state,
      nextId: saved.nextId,
      invoices: new Map(saved.invoices),
      payments: saved.payments,
      offline: saved.offline,
      checkouts: new Map(saved.checkouts),
    };
  } catch {
    return state;
  }
}

function save(): void {
  if (!persist) return;
  const state = st();
  const data: Persisted = {
    nextId: state.nextId,
    invoices: [...state.invoices.entries()],
    payments: state.payments,
    offline: state.offline,
    checkouts: [...state.checkouts.entries()],
  };
  try {
    window.sessionStorage.setItem(PERSIST_KEY, JSON.stringify(data));
  } catch {
    // Storage full or blocked: mock state stays in memory only.
  }
}

function st(): PortalState {
  let state = states.get(db);
  if (!state) {
    state = load(createState());
    states.set(db, state);
  }
  return state;
}

function nextId(): number {
  const state = st();
  state.nextId += 1;
  return state.nextId;
}

/* ------------------------------------ builders ----------------------------------- */

function feeTotals(studentId: number) {
  const lines = (st().invoices.get(studentId) ?? []).flatMap((i) => i.lines);
  const balance = lines.reduce((a, l) => a + cents(l.balance), 0);
  const fine = lines.reduce((a, l) => a + cents(l.accrued_fine), 0);
  const overdue = lines.filter((l) => l.is_overdue).reduce((a, l) => a + cents(l.balance), 0);
  const next = lines
    .filter((l) => cents(l.balance) > 0 && !l.is_overdue)
    .sort((a, b) => a.due_date.localeCompare(b.due_date))[0];
  return { lines, balance, fine, overdue, next };
}

function exams(studentId: number): PortalExamSummary[] {
  return [
    {
      exam_id: 301,
      exam_name: "Mid-term",
      exam_group_name: "Term exams",
      exam_type: "marks",
      published_at: new Date(Date.now() - 5 * 86_400_000).toISOString(),
      percentage: studentId === 103 ? "71.50" : "86.25",
      grade: studentId === 103 ? "B" : "A",
      gpa: null,
      status: "pass",
      rank: studentId === 103 ? 9 : 3,
    },
  ];
}

function examResult(studentId: number, examId: number): PortalExamResult | null {
  const exam = exams(studentId).find((e) => e.exam_id === examId);
  if (!exam) return null;
  const subjects = [
    ["Mathematics", "92.00"],
    ["Science", "84.00"],
    ["English", "78.00"],
    ["History", "91.00"],
  ] as const;
  return {
    exam,
    subjects: subjects.map(([name, marks], i) => ({
      exam_subject_id: i + 1,
      subject_id: i + 1,
      name,
      status: "present",
      marks,
      max_marks: "100.00",
      pass_marks: "33.00",
      credit_hours: "0.00",
      counted: true,
      percentage: marks,
      grade: Number(marks) >= 80 ? "A" : "B",
      grade_point: null,
      passed: true,
    })),
    total_obtained: "345.00",
    total_max: "400.00",
    division: "First",
    teacher_remark: "Consistent effort. Keep it up!",
  };
}

function schedule(studentId: number): ExamScheduleRow[] {
  const kid = KIDS.find((k) => k.id === studentId);
  return ["Mathematics", "Science", "English"].map((subject, i) => ({
    id: 400 + i,
    exam_id: 302,
    exam_name: "Final exam",
    exam_group_name: "Term exams",
    class_section_id: 1,
    class_section_label: kid?.class_section_label ?? null,
    subject_id: i + 1,
    subject_name: subject,
    subject_code: null,
    exam_date: addDays(10 + i),
    start_time: "09:30:00",
    duration_minutes: 120,
    room: `R-${101 + i}`,
    max_marks: "100.00",
    pass_marks: "33.00",
  }));
}

function timetable(): PortalTimetableEntry[] {
  const subjects = ["Mathematics", "English", "Science", "History", "Art"];
  const entries: PortalTimetableEntry[] = [];
  for (let day = 0; day < 5; day++) {
    for (let p = 0; p < 4; p++) {
      const subject = subjects[(day + p) % subjects.length] ?? "Study";
      entries.push({
        id: day * 10 + p + 1,
        day_of_week: day,
        start_time: `${String(8 + p).padStart(2, "0")}:00:00`,
        end_time: `${String(8 + p).padStart(2, "0")}:45:00`,
        subject_name: subject,
        subject_code: subject.slice(0, 3).toUpperCase(),
        teacher_name: ["Ms. Rivera", "Mr. Chen", "Mrs. Osei"][(day + p) % 3] ?? null,
        room: `R-${10 + p}`,
      });
    }
  }
  return entries;
}

const TYPES = [
  { id: 1, code: "present", name: "Present", short_code: "P" },
  { id: 2, code: "late", name: "Late", short_code: "L" },
  { id: 3, code: "absent", name: "Absent", short_code: "A" },
  { id: 4, code: "half_day", name: "Half Day", short_code: "F" },
  { id: 5, code: "leave", name: "Leave", short_code: "LV" },
  { id: 6, code: "holiday", name: "Holiday", short_code: "H" },
];

function attendanceMonth(studentId: number, year: number, month: number) {
  const last = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const today = iso(new Date());
  const days = [];
  const marks: (string | null)[] = [];
  const counts: Record<string, number> = Object.fromEntries(TYPES.map((t) => [t.code, 0]));
  let working = 0;
  let present = 0;
  for (let d = 1; d <= last; d++) {
    const date = `${year}-${String(month).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    const weekday = new Date(`${date}T00:00:00Z`).getUTCDay();
    const off = weekday === 0;
    days.push({ date, is_holiday: false, is_weekly_off: off, holiday_name: null });
    if (off || date > today) {
      marks.push(null);
      continue;
    }
    const pick = (d * 7 + studentId) % 20;
    const type = pick === 0 ? TYPES[2] : pick === 1 ? TYPES[1] : pick === 2 ? TYPES[4] : TYPES[0];
    if (!type) continue;
    marks.push(type.short_code);
    counts[type.code] = (counts[type.code] ?? 0) + 1;
    working += 1;
    if (type.code === "present" || type.code === "late") present += 1;
  }
  return {
    student_id: studentId,
    year,
    month,
    days,
    marks,
    types: TYPES,
    counts,
    working_days: working,
    present_days: present.toFixed(2),
    percentage: working ? ((present / working) * 100).toFixed(2) : null,
  };
}

function profile(studentId: number, user: MockAccount): PortalProfile {
  const kid = KIDS.find((k) => k.id === studentId) ?? KIDS[0];
  const family = kid && kid.id === 101;
  return {
    id: studentId,
    admission_no: kid?.admission_no ?? "",
    admission_date: "2021-06-01",
    full_name: kidName(studentId),
    first_name: kid?.first ?? "",
    middle_name: null,
    last_name: kid?.last ?? null,
    gender: kid?.gender ?? null,
    date_of_birth: "2014-03-12",
    blood_group: "O+",
    religion: null,
    category_name: "General",
    house_name: "Blue House",
    mobile_no: null,
    email: null,
    current_address: "12 Cedar Street",
    permanent_address: null,
    city: "Springfield",
    state: null,
    postal_code: "12345",
    photo_url: null,
    enrollment: kid
      ? {
          academic_year: { id: 1, name: "2026-27" },
          class_section_label: kid.class_section_label,
          roll_no: kid.roll_no,
          status: "active",
        }
      : null,
    guardians: [
      {
        father_name: family ? "Imran Khan" : "Omar Haddad",
        father_phone: "+1 555 0100",
        father_occupation: "Engineer",
        mother_name: family ? "Sara Khan" : "Mona Haddad",
        mother_phone: null,
        mother_occupation: null,
        guardian_is: "father",
        guardian_name: family ? "Imran Khan" : "Omar Haddad",
        guardian_relation: "Father",
        guardian_phone: "+1 555 0100",
        guardian_email: user.user_type === "parent" ? user.email : null,
        guardian_address: null,
      },
    ],
    documents: [
      {
        id: 1,
        title: "Birth certificate",
        file_name: "birth-certificate.pdf",
        content_type: "application/pdf",
        size_bytes: 120_000,
        created_at: nowIso(),
      },
    ],
    timeline:
      user.user_type === "parent"
        ? null // parent panel: student_timeline is off in the mock settings
        : [
            {
              id: 1,
              title: "Science fair – first prize",
              entry_date: addDays(-60),
              description: "Project on renewable energy.",
              has_file: false,
            },
          ],
    can_edit: false,
  };
}

function visibleNotices(user: MockAccount): Notice[] {
  const state = st();
  return state.notices.map((n) => ({ ...n, is_read: state.readNotices.has(`${user.id}:${n.id}`) }));
}

function notificationsFor(user: MockAccount) {
  return st()
    .notifications.filter((n) => n.user_id === user.id)
    .map(({ user_id: _owner, ...rest }) => rest);
}

function applyPayment(studentId: number, lineIds: number[], source: FeePayment["source"]) {
  const state = st();
  const invoices = state.invoices.get(studentId) ?? [];
  let total = 0;
  const allocations: FeePayment["allocations"] = [];
  const updated = invoices.map((invoice) =>
    recompute({
      ...invoice,
      lines: invoice.lines.map((line) => {
        if (!lineIds.includes(line.id)) return line;
        const due = cents(line.balance) + cents(line.accrued_fine);
        total += due;
        allocations.push({
          id: nextId(),
          invoice_line_id: line.id,
          amount: money(due),
          description: line.description,
        });
        return {
          ...line,
          paid_amount: money(cents(line.paid_amount) + cents(line.balance)),
          balance: "0.00",
          accrued_fine: "0.00",
          is_overdue: false,
        };
      }),
    }),
  );
  state.invoices.set(studentId, updated);
  const payment: FeePayment = {
    id: nextId(),
    receipt_no: `RC-${nextId()}`,
    student_id: studentId,
    amount: money(total),
    currency: "USD",
    method: "online",
    source,
    status: "completed",
    reference: null,
    paid_at: nowIso(),
    provider: "stripe",
    allocations,
    created_at: nowIso(),
  };
  state.payments.unshift(payment);
  return payment;
}

/* ------------------------------------ handlers ----------------------------------- */

const S = `${API}/portal/students/:sid`;

export const portalHandlers = [
  http.get(
    `${S}/summary`,
    portal(({ sid, user }) => {
      const kid = KIDS.find((k) => k.id === sid);
      const fees = feeTotals(sid);
      const month = attendanceMonth(sid, new Date().getFullYear(), new Date().getMonth() + 1);
      const result = exams(sid)[0] ?? null;
      return HttpResponse.json({
        student: {
          id: sid,
          full_name: kidName(sid),
          admission_no: kid?.admission_no ?? "",
          class_section_label: kid?.class_section_label ?? null,
          roll_no: kid?.roll_no ?? null,
          photo_url: null,
        },
        academic_year: { id: 1, name: "2026-27" },
        today: iso(new Date()),
        attendance: {
          working_days: month.working_days,
          present_days: month.present_days,
          percentage: month.percentage,
          today_status: null,
        },
        fees: {
          currency: "USD",
          total_balance: money(fees.balance),
          total_accrued_fine: money(fees.fine),
          overdue_amount: money(fees.overdue),
          next_due_date: fees.next?.due_date ?? null,
          next_due_amount: fees.next?.balance ?? null,
        },
        upcoming_exams: schedule(sid).map((r) => ({
          exam_id: r.exam_id,
          exam_name: r.exam_name,
          subject_name: r.subject_name,
          exam_date: r.exam_date,
          start_time: r.start_time,
          room: r.room,
        })),
        latest_result: result
          ? {
              exam_id: result.exam_id,
              exam_name: result.exam_name,
              percentage: result.percentage,
              grade: result.grade,
              status: result.status,
              published_at: result.published_at,
            }
          : null,
        latest_notices: visibleNotices(user).map((n) => ({
          id: n.id,
          title: n.title,
          publish_date: n.publish_date,
          is_read: n.is_read,
        })),
        pending_leave_requests: st().leaves.filter(
          (l) => l.student_id === sid && l.status === "pending",
        ).length,
        unread_notifications: notificationsFor(user).filter((n) => n.read_at === null).length,
      });
    }),
  ),
  http.get(
    `${S}/profile`,
    portal(({ sid, user }) => HttpResponse.json(profile(sid, user))),
  ),
  http.get(
    `${S}/documents/:docId/download`,
    portal(({ params }) =>
      params.docId === "1" ? pdf("birth-certificate.pdf") : error(404, "not_found", "Not found"),
    ),
  ),
  http.get(
    `${S}/timeline/:entryId/file`,
    portal(() => pdf("timeline.pdf")),
  ),
  http.get(
    `${S}/timetable`,
    portal(({ sid }) =>
      HttpResponse.json({
        academic_year_id: 1,
        class_section_label: KIDS.find((k) => k.id === sid)?.class_section_label ?? null,
        week_start_day: 0,
        entries: timetable(),
      }),
    ),
  ),
  http.get(
    `${S}/attendance`,
    portal(({ sid, url }) => {
      const year = Number(url.searchParams.get("year"));
      const month = Number(url.searchParams.get("month"));
      if (!year || !month || month < 1 || month > 12) {
        return error(422, "validation_error", "Invalid month");
      }
      return HttpResponse.json(attendanceMonth(sid, year, month));
    }),
  ),

  /* Leave */
  http.get(
    `${S}/leave-requests`,
    portal(({ sid, url }) =>
      HttpResponse.json(
        page(
          st()
            .leaves.filter((l) => l.student_id === sid)
            .sort((a, b) => b.from_date.localeCompare(a.from_date)),
          url,
        ),
      ),
    ),
  ),
  http.post(
    `${S}/leave-requests`,
    portal(async ({ sid, request, user }) => {
      const body = (await request.json()) as LeaveFormValues;
      if (!body.from_date || !body.to_date || !body.reason?.trim()) {
        return error(422, "validation_error", "Missing fields");
      }
      if (body.from_date < iso(new Date())) {
        return HttpResponse.json(
          {
            error: {
              code: "validation_error",
              message: "Leave cannot start in the past",
              details: { from_date: "Leave cannot start in the past" },
            },
          },
          { status: 422 },
        );
      }
      const kid = KIDS.find((k) => k.id === sid);
      const days =
        Math.round((Date.parse(body.to_date) - Date.parse(body.from_date)) / 86_400_000) + 1;
      const leave: LeaveRequest = {
        id: nextId(),
        enrollment_id: sid + 4900,
        student_id: sid,
        student_name: kidName(sid),
        admission_no: kid?.admission_no ?? "",
        class_section_id: 1,
        class_section_label: kid?.class_section_label ?? "",
        from_date: body.from_date,
        to_date: body.to_date,
        days,
        reason: body.reason.trim(),
        document_file_id: body.document_file_id,
        status: "pending",
        applied_by_user_id: user.id,
        reviewed_by_user_id: null,
        reviewed_at: null,
        review_note: null,
        created_at: nowIso(),
      };
      st().leaves.unshift(leave);
      return HttpResponse.json(leave, { status: 201 });
    }),
  ),
  http.post(
    `${S}/leave-requests/:leaveId/cancel`,
    portal(({ sid, params }) => {
      const leave = st().leaves.find(
        (l) => l.id === Number(params.leaveId) && l.student_id === sid,
      );
      if (!leave) return error(404, "not_found", "Leave request not found");
      if (leave.status !== "pending") {
        return error(409, "not_pending", "Only pending requests can be cancelled");
      }
      leave.status = "cancelled";
      return HttpResponse.json(leave);
    }),
  ),
  http.get(
    `${S}/leave-requests/:leaveId/document`,
    portal(() => pdf("leave-document.pdf")),
  ),
  http.post(
    `${API}/portal/uploads`,
    portal(async ({ request, user }) => {
      const form = await request.formData();
      const file = form.get("file");
      if (!(file instanceof File)) return error(422, "validation_error", "file is required");
      if (!/\.(pdf|jpe?g|png|webp|docx?)$/i.test(file.name)) {
        return error(422, "file_rejected", "This file type is not allowed");
      }
      const id = nextId();
      st().uploads.set(id, { id, name: file.name, owner: user.id });
      return HttpResponse.json(
        { id, original_name: file.name, content_type: file.type, size_bytes: file.size },
        { status: 201 },
      );
    }),
  ),

  /* Exams */
  http.get(
    `${S}/exam-results`,
    portal(({ sid }) => HttpResponse.json(exams(sid))),
  ),
  http.get(
    `${S}/exam-results/:examId`,
    portal(({ sid, params }) => {
      const result = examResult(sid, Number(params.examId));
      return result ? HttpResponse.json(result) : error(404, "not_found", "Exam result not found");
    }),
  ),
  http.get(
    `${S}/exam-results/:examId/marksheet.pdf`,
    portal(({ sid, params }) =>
      examResult(sid, Number(params.examId))
        ? pdf(`marksheet-${params.examId}.pdf`)
        : error(404, "not_found", "Exam result not found"),
    ),
  ),
  http.get(
    `${S}/exam-schedule`,
    portal(({ sid }) => HttpResponse.json(schedule(sid))),
  ),
  http.get(
    `${S}/admit-cards`,
    portal(({ sid }) => {
      const rows = schedule(sid);
      return HttpResponse.json([
        {
          exam_id: 302,
          exam_name: "Final exam",
          exam_group_name: "Term exams",
          first_date: rows[0]?.exam_date ?? null,
          last_date: rows[rows.length - 1]?.exam_date ?? null,
          papers: rows.length,
        },
      ]);
    }),
  ),
  http.get(
    `${S}/admit-cards/:examId/admit-card.pdf`,
    portal(({ params }) =>
      params.examId === "302"
        ? pdf("admit-card-302.pdf")
        : error(404, "not_found", "Admit card not found"),
    ),
  ),

  /* Fees */
  http.get(
    `${API}/portal/fees/students/:sid/account`,
    portal(({ sid }) => {
      const fees = feeTotals(sid);
      const kid = KIDS.find((k) => k.id === sid);
      return HttpResponse.json({
        student_id: sid,
        admission_no: kid?.admission_no ?? "",
        full_name: kidName(sid),
        class_section_label: kid?.class_section_label ?? null,
        enrollment_id: sid + 4900,
        as_of: iso(new Date()),
        total_balance: money(fees.balance),
        total_accrued_fine: money(fees.fine),
        invoices: st().invoices.get(sid) ?? [],
      });
    }),
  ),
  http.get(
    `${API}/portal/fees/students/:sid/payments`,
    portal(({ sid, url }) =>
      HttpResponse.json(
        page(
          st().payments.filter((p) => p.student_id === sid),
          url,
        ),
      ),
    ),
  ),
  http.get(
    `${API}/portal/fees/payments/:pid/receipt`,
    portal(({ user, params }) => {
      const payment = st().payments.find((p) => p.id === Number(params.pid));
      if (!payment || !ownedIds(user).includes(payment.student_id)) {
        return error(404, "not_found", "Payment not found");
      }
      return pdf(`receipt-${payment.receipt_no}.pdf`);
    }),
  ),
  http.get(
    `${API}/portal/fees/students/:sid/offline-payments`,
    portal(({ sid, url }) =>
      HttpResponse.json(
        page(
          st().offline.filter((o) => o.student_id === sid),
          url,
        ),
      ),
    ),
  ),
  http.post(
    `${API}/portal/fees/students/:sid/offline-payments`,
    portal(async ({ sid, request, user }) => {
      const form = await request.formData();
      const file = form.get("file");
      if (!(file instanceof File)) return error(422, "validation_error", "file is required");
      const lines = JSON.parse(String(form.get("lines") ?? "[]")) as {
        line_id: number;
        amount: string;
      }[];
      const amount = String(form.get("amount") ?? "0");
      const sum = lines.reduce((a, l) => a + cents(l.amount), 0);
      if (sum !== cents(amount)) {
        return error(422, "amount_mismatch", "The amount must equal the sum of the lines");
      }
      const row: OfflineSubmission = {
        id: nextId(),
        student_id: sid,
        amount,
        requested_lines: lines,
        paid_on: String(form.get("paid_on") ?? ""),
        bank_from: (form.get("bank_from") as string | null) ?? null,
        bank_account_to: (form.get("bank_account_to") as string | null) ?? null,
        reference: String(form.get("reference") ?? ""),
        note: (form.get("note") as string | null) ?? null,
        slip_file_id: nextId(),
        status: "pending",
        reviewed_at: null,
        review_note: null,
        payment_id: null,
        receipt_no: null,
        created_at: nowIso(),
      };
      void user;
      st().offline.unshift(row);
      save();
      return HttpResponse.json(row, { status: 201 });
    }),
  ),
  http.get(
    `${API}/portal/fees/offline-payments/:id/slip`,
    portal(({ user, params }) => {
      const row = st().offline.find((o) => o.id === Number(params.id));
      if (!row || !ownedIds(user).includes(row.student_id)) {
        return error(404, "not_found", "Offline payment not found");
      }
      return pdf(`slip-${row.id}.pdf`);
    }),
  ),
  http.get(
    `${API}/portal/fees/gateways`,
    portal(() => HttpResponse.json([{ provider: "stripe", display_name: "Card (Stripe)" }])),
  ),
  http.post(
    `${API}/portal/fees/checkout`,
    portal(async ({ request, user }) => {
      const body = (await request.json()) as CheckoutStart;
      if (!ownedIds(user).includes(body.student_id)) {
        return error(404, "not_found", "Student not found");
      }
      const state = st();
      const existing = [...state.checkouts.values()].find(
        (c) => c.owner === user.id && c.idempotency_key === body.idempotency_key,
      );
      if (existing) return HttpResponse.json(existing, { status: 201 });
      const lines = (state.invoices.get(body.student_id) ?? [])
        .flatMap((i) => i.lines)
        .filter((l) => body.line_ids.includes(l.id));
      const total = lines.reduce(
        (a, l) => a + cents(l.balance) + (body.include_fines ? cents(l.accrued_fine) : 0),
        0,
      );
      if (total <= 0) return error(422, "nothing_due", "Nothing is due on the selected lines");
      const ref = `pi-mock-${nextId()}`;
      const origin = typeof window !== "undefined" ? window.location.origin : "http://localhost";
      const checkout = {
        public_ref: ref,
        provider: body.provider,
        status: "pending" as const,
        amount: money(total),
        currency: "USD",
        // The mock "provider" sends the browser straight back to the return page.
        redirect_url: `${origin}/portal/fees/payment-return?ref=${ref}&session_id=cs_mock_${ref}`,
        client_params: {},
        lines: lines.map((l) => ({
          invoice_line_id: l.id,
          amount: l.balance,
          fine_amount: body.include_fines ? l.accrued_fine : "0.00",
        })),
        fee_payment_id: null,
        receipt_no: null,
        failure_reason: null,
        student_id: body.student_id,
        owner: user.id,
        idempotency_key: body.idempotency_key,
      };
      state.checkouts.set(ref, checkout);
      save();
      return HttpResponse.json(checkout, { status: 201 });
    }),
  ),
  http.get(
    `${API}/portal/fees/checkout/:ref`,
    portal(({ user, params }) => {
      const checkout = st().checkouts.get(String(params.ref));
      if (!checkout || checkout.owner !== user.id) {
        return error(404, "not_found", "Payment not found");
      }
      return HttpResponse.json(checkout);
    }),
  ),
  http.post(
    `${API}/portal/fees/checkout/:ref/verify`,
    portal(async ({ user, params, request }) => {
      const checkout = st().checkouts.get(String(params.ref));
      if (!checkout || checkout.owner !== user.id) {
        return error(404, "not_found", "Payment not found");
      }
      const body = (await request.json()) as { session_id?: string };
      if (checkout.status === "succeeded") return HttpResponse.json(checkout);
      if (body.session_id !== `cs_mock_${checkout.public_ref}`) {
        return error(422, "verification_failed", "The payment could not be verified");
      }
      const payment = applyPayment(
        checkout.student_id,
        checkout.lines.map((l) => l.invoice_line_id),
        "online",
      );
      Object.assign(checkout, {
        status: "succeeded",
        fee_payment_id: payment.id,
        receipt_no: payment.receipt_no,
      });
      save();
      return HttpResponse.json(checkout);
    }),
  ),

  /* Notices */
  http.get(
    `${API}/portal/notices`,
    portal(({ user, url }) => {
      const q = (url.searchParams.get("q") ?? "").trim().toLowerCase();
      const rows = visibleNotices(user).filter((n) => !q || n.title.toLowerCase().includes(q));
      return HttpResponse.json(page(rows, url));
    }),
  ),
  http.get(
    `${API}/portal/notices/:id`,
    portal(({ user, params }) => {
      const notice = visibleNotices(user).find((n) => n.id === Number(params.id));
      return notice ? HttpResponse.json(notice) : error(404, "not_found", "Notice not found");
    }),
  ),
  http.post(
    `${API}/portal/notices/:id/read`,
    portal(({ user, params }) => {
      const id = Number(params.id);
      if (!st().notices.some((n) => n.id === id)) {
        return error(404, "not_found", "Notice not found");
      }
      st().readNotices.add(`${user.id}:${id}`);
      return HttpResponse.json(visibleNotices(user).find((n) => n.id === id));
    }),
  ),

  /* In-app notifications (any signed-in user; the portal only uses its own). */
  http.get(
    `${API}/notifications`,
    portal(
      ({ user, url }) => {
        const unreadOnly = url.searchParams.get("unread_only") === "true";
        const rows = notificationsFor(user).filter((n) => !unreadOnly || n.read_at === null);
        return HttpResponse.json(page(rows, url));
      },
      { allowStaff: true },
    ),
  ),
  http.get(
    `${API}/notifications/unread-count`,
    portal(
      ({ user }) =>
        HttpResponse.json({ count: notificationsFor(user).filter((n) => !n.read_at).length }),
      { allowStaff: true },
    ),
  ),
  http.post(
    `${API}/notifications/read-all`,
    portal(
      ({ user }) => {
        let updated = 0;
        for (const n of st().notifications) {
          if (n.user_id === user.id && n.read_at === null) {
            n.read_at = nowIso();
            updated += 1;
          }
        }
        return HttpResponse.json({ updated });
      },
      { allowStaff: true },
    ),
  ),
  http.post(
    `${API}/notifications/:id/read`,
    portal(
      ({ user, params }) => {
        const row = st().notifications.find(
          (n) => n.id === Number(params.id) && n.user_id === user.id,
        );
        if (!row) return error(404, "not_found", "Notification not found");
        row.read_at ??= nowIso();
        const { user_id: _owner, ...rest } = row;
        return HttpResponse.json(rest);
      },
      { allowStaff: true },
    ),
  ),
];
