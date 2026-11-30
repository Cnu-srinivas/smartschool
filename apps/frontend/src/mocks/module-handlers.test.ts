import { describe, expect, it } from "vitest";

import { env } from "@/lib/env";

const API = env.NEXT_PUBLIC_API_URL;

async function login(username: string, password: string): Promise<string> {
  const response = await fetch(`${API}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  const body = (await response.json()) as { access_token: string };
  return body.access_token;
}

async function get(path: string, token: string) {
  return fetch(`${API}${path}`, { headers: { Authorization: `Bearer ${token}` } });
}

/** The first request each admin page makes: all must be served by the module mocks. */
const PAGES = [
  "/students?status=active",
  "/students/101",
  "/student-categories",
  "/admissions",
  "/admissions/settings",
  "/classes",
  "/sections",
  "/subjects",
  "/subject-groups",
  "/class-teachers",
  "/timetables/class/100",
  "/timetables/teacher/502",
  "/attendance/settings",
  "/attendance/types",
  "/attendance/holidays",
  "/attendance/sheet?class_section_id=100&date=2026-01-05",
  "/attendance/leave-requests",
  "/attendance/devices",
  "/attendance/reports/daily-summary",
  "/grading-scales",
  "/mark-divisions",
  "/exam-groups",
  "/exams",
  "/exams/1401/subjects",
  "/exams/1401/students",
  "/exams/1401/results?class_section_id=100",
  "/exam-schedule?class_section_id=100",
  "/exam-print-templates?kind=marksheet",
  "/fee-types",
  "/fee-groups",
  "/fee-structures",
  "/fee-discounts",
  "/fee-invoices",
  "/fee-collection/students",
  "/fee-payments",
  "/fee-reminders/rules",
  "/offline-payments",
  "/payments/gateways",
  "/expense-heads",
  "/expenses",
  "/hr/settings",
  "/departments",
  "/staff",
  "/staff/501",
  "/staff-attendance",
  "/leave-types",
  "/leave-requests",
  "/payslips",
  "/communications/events",
  "/communications/templates/events?channel=email",
  "/communications/logs",
  "/communications/scheduled",
  "/communications/login-credentials/users",
  "/notices",
  "/dashboard/widgets",
];

describe("admin module mocks", () => {
  it("serve every admin page's first request for the superadmin", async () => {
    const token = await login("admin", "admin123");
    const failures: string[] = [];
    for (const path of PAGES) {
      const response = await get(path, token);
      if (response.status !== 200) failures.push(`${path} -> ${response.status}`);
    }
    expect(failures).toEqual([]);
  });

  it("enforce permissions like the backend", async () => {
    const token = await login("student", "student123");
    expect((await get("/staff", token)).status).toBe(403);
    const teacher = await login("teacher", "teacher123");
    expect((await get("/payments/gateways", teacher)).status).toBe(403);
  });

  it("move balances when a payment is collected", async () => {
    const token = await login("admin", "admin123");
    const account = (await (await get("/fee-collection/students/102", token)).json()) as {
      total_balance: string;
      invoices: { lines: { id: number; balance: string }[] }[];
    };
    const line = account.invoices[0]?.lines.find((l) => Number(l.balance) > 0);
    expect(line).toBeDefined();
    const response = await fetch(`${API}/fee-payments`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        student_id: 102,
        method: "cash",
        allocations: [{ line_id: line?.id, amount: "100.00", fine_amount: "0.00" }],
      }),
    });
    expect(response.status).toBe(201);
    const after = (await (await get("/fee-collection/students/102", token)).json()) as {
      total_balance: string;
    };
    expect(Number(after.total_balance)).toBe(Number(account.total_balance) - 100);
  });
});
