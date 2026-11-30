/**
 * In-memory data behind the MSW mocks (dev + tests). Mirrors the backend contract
 * (apps/backend/app/modules/*\/schemas.py), not its implementation. Reset between
 * tests with `resetMockDb()`.
 */
import {
  MODULES,
  MODULE_LABELS,
  PORTAL_FEATURES,
  RESOURCES,
  CORE_MODULES,
  type ResourceKey,
} from "@/config/resources";
import type { AcademicYear } from "@/features/academic-years/schemas";
import type { AuditLog } from "@/features/audit-logs/schemas";
import type { Me } from "@/features/auth/schemas";
import type { FileMeta } from "@/features/files/schemas";
import type { CatalogModule, Role } from "@/features/roles/schemas";
import type { SchoolSettings } from "@/features/settings/schemas";
import type { UserAccount } from "@/features/users/schemas";

export interface MockAccount {
  id: number;
  username: string;
  password: string;
  email: string | null;
  full_name: string;
  user_type: Me["user_type"];
  role_id: number | null;
  is_active: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
  created_at: string;
  staff_id: number | null;
  student_id: number | null;
  guardian_id: number | null;
  children: Me["children"];
}

function label(resource: string): string {
  const text = resource.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Same tree as GET /permissions. */
export function buildCatalog(): CatalogModule[] {
  return MODULES.map((module) => ({
    key: module,
    label: MODULE_LABELS[module],
    is_core: CORE_MODULES.includes(module),
    resources: (Object.entries(RESOURCES) as [ResourceKey, (typeof RESOURCES)[ResourceKey]][])
      .filter(([, def]) => def.module === module)
      .map(([key, def]) => ({
        key,
        label: label(key),
        actions: [...def.actions],
        permissions: def.actions.map((a) => `${key}:${a}`),
      })),
  })).filter((m) => m.resources.length > 0);
}

const now = () => new Date().toISOString();
const daysAgo = (days: number, hour = 9) => {
  const d = new Date();
  d.setDate(d.getDate() - days);
  d.setHours(hour, (days * 7) % 60, 0, 0);
  return d.toISOString();
};

const FIRST = [
  "Aisha",
  "Rahul",
  "Maria",
  "John",
  "Fatima",
  "Chen",
  "Olu",
  "Sara",
  "David",
  "Priya",
  "Omar",
  "Grace",
];
const LAST = [
  "Khan",
  "Sharma",
  "Garcia",
  "Smith",
  "Ali",
  "Wei",
  "Adeyemi",
  "Cohen",
  "Brown",
  "Nair",
  "Haddad",
  "Okafor",
];

export interface MockDb {
  catalog: CatalogModule[];
  roles: Role[];
  accounts: MockAccount[];
  academicYears: AcademicYear[];
  settings: SchoolSettings;
  auditLogs: AuditLog[];
  files: Map<number, FileMeta>;
  nextId: number;
}

function createDb(): MockDb {
  const catalog = buildCatalog();
  const allKeys = catalog.flatMap((m) => m.resources.flatMap((r) => r.permissions));
  const grant = (resources: string[], actions: string[] = ["view", "add", "edit", "delete"]) =>
    resources.flatMap((r) => actions.map((a) => `${r}:${a}`)).filter((k) => allKeys.includes(k));
  const role = (
    id: number,
    name: string,
    description: string,
    permissions: string[],
    extra: Partial<Role> = {},
  ): Role => ({
    id,
    name,
    description,
    is_system: true,
    is_superadmin: false,
    is_active: true,
    permissions: [...new Set(permissions)].sort(),
    user_count: 0,
    ...extra,
  });
  const roles: Role[] = [
    role(1, "Super Admin", "Full access to everything.", allKeys, { is_superadmin: true }),
    role(
      2,
      "Admin",
      "School administration.",
      allKeys.filter((k) => !k.startsWith("role:delete")),
    ),
    role(3, "Teacher", "Classes, attendance, exams and homework.", [
      ...grant(
        [
          "student",
          "class",
          "section",
          "subject",
          "class_timetable",
          "notice_board",
          "academic_year_switch",
        ],
        ["view"],
      ),
      ...grant(
        ["student_attendance", "homework", "lesson_plan", "lesson", "topic", "exam_marks"],
        ["view", "add", "edit"],
      ),
      ...grant(["staff_leave_request"], ["view", "add"]),
    ]),
    role(4, "Accountant", "Fees, income and expenses.", [
      ...grant([
        "collect_fees",
        "fees_type",
        "fees_group",
        "fees_master",
        "fees_discount",
        "offline_bank_payment",
        "income",
        "income_head",
        "expense",
        "expense_head",
      ]),
      ...grant(["fees_collection_report", "income_report", "expense_report", "student"], ["view"]),
    ]),
    role(
      5,
      "Librarian",
      "Library management.",
      grant(["book", "book_issue_return", "library_member_student", "library_member_staff"]),
    ),
    role(
      6,
      "Receptionist",
      "Front office.",
      grant([
        "admission_enquiry",
        "visitor_book",
        "phone_call_log",
        "postal_dispatch",
        "postal_receive",
        "complaint",
      ]),
    ),
  ];

  const staff = (
    id: number,
    username: string,
    password: string,
    full_name: string,
    role_id: number,
    extra: Partial<MockAccount> = {},
  ): MockAccount => ({
    id,
    username,
    password,
    email: `${username}@school.test`,
    full_name,
    user_type: "staff",
    role_id,
    is_active: true,
    must_change_password: false,
    last_login_at: daysAgo(id % 9),
    created_at: daysAgo(300 + id),
    staff_id: 500 + id,
    student_id: null,
    guardian_id: null,
    children: [],
    ...extra,
  });

  const accounts: MockAccount[] = [
    staff(1, "admin", "admin123", "Super Admin", 1),
    staff(2, "teacher", "teacher123", "Maria Garcia", 3),
    staff(3, "accountant", "accountant123", "Rahul Sharma", 4),
    staff(6, "newhire", "newhire123", "Sara Cohen", 3, {
      must_change_password: true,
      last_login_at: null,
    }),
    {
      id: 4,
      username: "student",
      password: "student123",
      email: "student@school.test",
      full_name: "Aisha Khan",
      user_type: "student",
      role_id: null,
      is_active: true,
      must_change_password: false,
      last_login_at: null,
      created_at: daysAgo(200),
      staff_id: null,
      student_id: 101,
      guardian_id: null,
      children: [],
    },
    {
      id: 5,
      username: "parent",
      password: "parent123",
      email: "parent@school.test",
      full_name: "Omar Haddad",
      user_type: "parent",
      role_id: null,
      is_active: true,
      must_change_password: false,
      last_login_at: null,
      created_at: daysAgo(200),
      staff_id: null,
      student_id: null,
      guardian_id: 301,
      children: [
        {
          student_id: 102,
          full_name: "Layla Haddad",
          class_section_label: "Class 5 - A",
          enrollment_id: 5002,
        },
        {
          student_id: 103,
          full_name: "Karim Haddad",
          class_section_label: "Class 2 - B",
          enrollment_id: 5003,
        },
      ],
    },
  ];
  for (let i = 0; i < 22; i++) {
    const first = FIRST[i % FIRST.length] ?? "Staff";
    const last = LAST[(i * 5) % LAST.length] ?? "Member";
    accounts.push(
      staff(
        10 + i,
        `${first.toLowerCase()}.${last.toLowerCase()}${i}`,
        "password123",
        `${first} ${last}`,
        [2, 3, 3, 3, 4, 5, 6][i % 7] ?? 3,
        {
          is_active: i % 9 !== 4,
          last_login_at: i % 4 === 0 ? null : daysAgo(i),
        },
      ),
    );
  }
  for (const r of roles) r.user_count = accounts.filter((a) => a.role_id === r.id).length;

  const academicYears: AcademicYear[] = [
    {
      id: 1,
      name: "2024-25",
      start_date: "2024-04-01",
      end_date: "2025-03-31",
      is_active: true,
      is_current: false,
    },
    {
      id: 2,
      name: "2025-26",
      start_date: "2025-04-01",
      end_date: "2026-03-31",
      is_active: true,
      is_current: true,
    },
    {
      id: 3,
      name: "2026-27",
      start_date: "2026-04-01",
      end_date: "2027-03-31",
      is_active: true,
      is_current: false,
    },
  ];

  const settings: SchoolSettings = {
    name: "Greenwood International School",
    code: "GIS-001",
    address: "12 Park Avenue, Springfield",
    phone: "+1 555 0100",
    email: "office@greenwood.test",
    website: null,
    logo_file_id: null,
    logo_url: null,
    currency_code: "USD",
    currency_symbol: "$",
    currency_position: "before",
    timezone: "UTC",
    date_format: "DD/MM/YYYY",
    locale: "en",
    is_rtl: false,
    start_month: 4,
    week_start_day: 0,
    current_academic_year: { id: 2, name: "2025-26" },
    attendance_mode: "daily",
    modules: Object.fromEntries(
      MODULES.map((m) => [m, !["alumni", "front_cms", "student_cv"].includes(m)]),
    ),
    student_portal: Object.fromEntries(PORTAL_FEATURES.map((f) => [f.key, true])),
    parent_portal: Object.fromEntries(
      PORTAL_FEATURES.map((f) => [f.key, f.key !== "student_timeline"]),
    ),
    student_panel_login: true,
    parent_panel_login: true,
    maintenance_mode: false,
    extra: {},
    updated_at: daysAgo(3),
  };

  const actions = [
    "create",
    "update",
    "delete",
    "login",
    "login_failed",
    "change_password",
  ] as const;
  const entities = ["role", "academic_year", "school_settings", "user", "student", "file"] as const;
  const auditLogs: AuditLog[] = Array.from({ length: 64 }, (_, i) => {
    const action = actions[i % actions.length] ?? "update";
    const actor = accounts[i % 4];
    const isAuth = action.startsWith("login") || action === "change_password";
    return {
      id: 1000 + i,
      actor_user_id: actor?.id ?? null,
      actor_label: actor?.username ?? null,
      action,
      entity_type: isAuth ? "user" : (entities[i % entities.length] ?? "role"),
      entity_id: String((i % 12) + 1),
      changes:
        action === "update"
          ? {
              name: { old: `Old name ${i}`, new: `New name ${i}` },
              is_active: { old: true, new: i % 2 === 0 },
            }
          : action === "create"
            ? { name: `Record ${i}` }
            : null,
      ip_address: `10.0.0.${(i % 250) + 1}`,
      user_agent: "Mozilla/5.0 (Macintosh) Safari/605.1",
      request_id: `req-${1000 + i}`,
      created_at: daysAgo(Math.floor(i / 3), 8 + (i % 9)),
    };
  });

  return {
    catalog,
    roles,
    accounts,
    academicYears,
    settings,
    auditLogs,
    files: new Map(),
    nextId: 10_000,
  };
}

export let db: MockDb = createDb();

export function resetMockDb(): void {
  db = createDb();
  tokens.clear();
  sessionStore.clear();
}

export function nextId(): number {
  db.nextId += 1;
  return db.nextId;
}

/* ------------------------------------ Sessions ----------------------------------- */

/** access token → account id (memory only, like the real in-memory token). */
export const tokens = new Map<string, number>();

/**
 * Stands in for the httpOnly `refresh_token` cookie. In the browser it survives
 * reloads via localStorage; in Node it is memory only.
 */
const SESSION_KEY = "msw.refresh_session";
let memorySession: number | null = null;
export const sessionStore = {
  get(): number | null {
    if (typeof window !== "undefined") {
      const value = Number(window.localStorage.getItem(SESSION_KEY));
      return Number.isInteger(value) && value > 0 ? value : null;
    }
    return memorySession;
  },
  set(accountId: number): void {
    if (typeof window !== "undefined") window.localStorage.setItem(SESSION_KEY, String(accountId));
    else memorySession = accountId;
  },
  clear(): void {
    if (typeof window !== "undefined") window.localStorage.removeItem(SESSION_KEY);
    memorySession = null;
  },
};

export function roleOf(account: MockAccount): Role | null {
  return account.role_id ? (db.roles.find((r) => r.id === account.role_id) ?? null) : null;
}

export function toMe(account: MockAccount): Me {
  const role = roleOf(account);
  const current = db.academicYears.find((y) => y.is_current) ?? null;
  return {
    id: account.id,
    username: account.username,
    email: account.email,
    full_name: account.full_name,
    user_type: account.user_type,
    role: role ? { id: role.id, name: role.name, is_superadmin: role.is_superadmin } : null,
    permissions: role ? [...role.permissions] : [],
    children: account.children,
    student_id: account.student_id,
    staff_id: account.user_type === "staff" ? account.staff_id : null,
    academic_year: current ? { id: current.id, name: current.name } : null,
    must_change_password: account.must_change_password,
  };
}

export function toUserAccount(account: MockAccount): UserAccount {
  const role = roleOf(account);
  return {
    id: account.id,
    username: account.username,
    email: account.email,
    full_name: account.full_name,
    user_type: account.user_type,
    role: role ? { id: role.id, name: role.name, is_superadmin: role.is_superadmin } : null,
    staff_id: account.staff_id,
    student_id: account.student_id,
    guardian_id: account.guardian_id,
    is_active: account.is_active,
    must_change_password: account.must_change_password,
    last_login_at: account.last_login_at,
    created_at: account.created_at,
  };
}

export { now };
