/**
 * MSW handlers mirroring the foundation API (apps/backend). Used by Vitest (msw/node)
 * and, with NEXT_PUBLIC_API_MOCKING=enabled, in the browser (./browser.ts).
 * Module agents: add your handlers in src/mocks/<module>.ts and spread them into
 * `handlers` below (see README → "Mocks").
 */
import { http, HttpResponse, delay, type HttpResponseResolver } from "msw";

import { env } from "@/lib/env";
import type { AcademicYearInput } from "@/features/academic-years/schemas";
import type { TokenResponse } from "@/features/auth/schemas";
import type { RoleCreate, RoleUpdate } from "@/features/roles/schemas";
import type { ModulesUpdate, PublicSettings, SettingsUpdate } from "@/features/settings/schemas";
import type { UserUpdate } from "@/features/users/schemas";

import { db, nextId, now, sessionStore, toMe, toUserAccount, tokens, type MockAccount } from "./db";
import { academicsHandlers } from "./academics-handlers";
import { attendanceHandlers } from "./attendance-handlers";
import { calendarHandlers } from "./calendar-handlers";
import { certificatesHandlers } from "./certificates-handlers";
import { chatHandlers } from "./chat-handlers";
import { cmsHandlers } from "./cms-handlers";
import { communicationsHandlers } from "./communications-handlers";
import { examsHandlers } from "./exams-handlers";
import { feesHandlers } from "./fees-handlers";
import { frontOfficeHandlers } from "./front-office-handlers";
import { downloadsHandlers } from "./downloads-handlers";
import { homeworkHandlers } from "./homework-handlers";
import { hrHandlers } from "./hr-handlers";
import { lessonPlanHandlers } from "./lesson-plan-handlers";
import { libraryInventoryHandlers } from "./library-inventory-handlers";
import { onlineExamsHandlers } from "./online-exams-handlers";
import { portalHandlers } from "./portal-handlers";
import { recordsHandlers } from "./records-handlers";
import { studentsHandlers } from "./students-handlers";
import { transportHostelHandlers } from "./transport-hostel-handlers";
import { systemConfigHandlers } from "./system-config-handlers";

const API = env.NEXT_PUBLIC_API_URL;
const ACCESS_TTL_SECONDS = 15 * 60;
const LATENCY_MS = env.NEXT_PUBLIC_API_MOCKING === "enabled" ? 150 : 0;

/* ------------------------------------ helpers ------------------------------------ */

export function apiError(status: number, code: string, message: string, details?: unknown) {
  return HttpResponse.json({ error: { code, message, details: details ?? null } }, { status });
}

function issueTokens(account: MockAccount): TokenResponse {
  const token = `mock-access-${account.id}-${Math.random().toString(36).slice(2)}`;
  tokens.set(token, account.id);
  sessionStore.set(account.id);
  return {
    access_token: token,
    token_type: "bearer",
    expires_in: ACCESS_TTL_SECONDS,
    user: toMe(account),
  };
}

function currentAccount(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const token = header.startsWith("Bearer ") ? header.slice(7) : "";
  const id = tokens.get(token);
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

type Params = Record<string, string | readonly string[] | undefined>;
type Guarded = (args: {
  request: Request;
  params: Params;
  account: MockAccount;
}) => Response | Promise<Response>;

/** Requires a valid bearer token and ANY of the given permissions, like `require_permission`. */
function guard(
  permissions: string | readonly string[] | null,
  handler: Guarded,
): HttpResponseResolver {
  return async ({ request, params }) => {
    await delay(LATENCY_MS);
    const account = currentAccount(request);
    if (!account) return apiError(401, "unauthorized", "Authentication required");
    const me = toMe(account);
    const required =
      permissions === null ? [] : typeof permissions === "string" ? [permissions] : permissions;
    if (
      required.length > 0 &&
      !me.role?.is_superadmin &&
      !required.some((p) => me.permissions.includes(p))
    ) {
      return apiError(
        403,
        "permission_denied",
        "You do not have permission to perform this action",
      );
    }
    return handler({ request, params: params as Params, account });
  };
}

const paramId = (params: Params) => Number(params.id);

/** Shared list semantics: ?page=&size=&sort=&q= plus filters (see backend core/pagination.py). */
export function paginate<T extends object>(
  rows: readonly T[],
  url: URL,
  {
    searchFields = [],
    sortable = [],
    filter,
  }: {
    searchFields?: (keyof T)[];
    sortable?: (keyof T)[];
    filter?: (row: T, params: URLSearchParams) => boolean;
  } = {},
) {
  const page = Math.max(1, Number(url.searchParams.get("page") ?? 1));
  const size = Math.min(200, Math.max(1, Number(url.searchParams.get("size") ?? 20)));
  const q = (url.searchParams.get("q") ?? "").trim().toLowerCase();
  const sort = url.searchParams.get("sort");

  let result = rows.filter((row) => (filter ? filter(row, url.searchParams) : true));
  if (q) {
    result = result.filter((row) =>
      searchFields.some((field) =>
        String((row as Record<keyof T, unknown>)[field] ?? "")
          .toLowerCase()
          .includes(q),
      ),
    );
  }
  if (sort) {
    const desc = sort.startsWith("-");
    const field = (desc ? sort.slice(1) : sort) as keyof T;
    if (!sortable.includes(field)) {
      return apiError(422, "validation_error", `Cannot sort by '${String(field)}'`, {
        sort: field,
        allowed: sortable,
      });
    }
    result = [...result].sort((a, b) => {
      const av = (a as Record<keyof T, unknown>)[field];
      const bv = (b as Record<keyof T, unknown>)[field];
      const cmp = String(av ?? "").localeCompare(String(bv ?? ""), undefined, { numeric: true });
      return desc ? -cmp : cmp;
    });
  }
  const start = (page - 1) * size;
  return HttpResponse.json({
    items: result.slice(start, start + size),
    total: result.length,
    page,
    size,
  });
}

function audit(
  account: MockAccount | null,
  action: string,
  entityType: string,
  entityId: string | number | null,
  changes: Record<string, unknown> | null = null,
) {
  db.auditLogs.unshift({
    id: nextId(),
    actor_user_id: account?.id ?? null,
    actor_label: account?.username ?? null,
    action,
    entity_type: entityType,
    entity_id: entityId === null ? null : String(entityId),
    changes,
    ip_address: "127.0.0.1",
    user_agent: "msw",
    request_id: `req-${db.nextId}`,
    created_at: now(),
  });
}

function publicSettings(): PublicSettings {
  const s = db.settings;
  return {
    name: s.name,
    logo_url: s.logo_url,
    locale: s.locale,
    is_rtl: s.is_rtl,
    timezone: s.timezone,
    date_format: s.date_format,
    currency_code: s.currency_code,
    currency_symbol: s.currency_symbol,
    currency_position: s.currency_position,
    student_panel_login: s.student_panel_login,
    parent_panel_login: s.parent_panel_login,
    maintenance_mode: s.maintenance_mode,
    week_start_day: s.week_start_day,
    attendance_mode: s.attendance_mode,
    modules: s.modules,
    student_portal: s.student_portal,
    parent_portal: s.parent_portal,
  };
}

const weakPassword = (password: string | undefined) =>
  !password || password.length < 8
    ? apiError(422, "weak_password", "Password must be at least 8 characters", {
        password: ["Password must be at least 8 characters"],
      })
    : null;

/* ------------------------------------- auth -------------------------------------- */

const authHandlers = [
  http.post(`${API}/auth/login`, async ({ request }) => {
    await delay(LATENCY_MS);
    const body = (await request.json()) as { username?: string; password?: string };
    const account = db.accounts.find(
      (a) =>
        (a.username === body.username || a.email === body.username) && a.password === body.password,
    );
    if (!account) {
      audit(null, "login_failed", "user", null, { username: body.username ?? "" });
      return apiError(401, "invalid_credentials", "Invalid username or password");
    }
    if (!account.is_active) return apiError(403, "account_disabled", "This account is disabled");
    if (
      (account.user_type === "student" && !db.settings.student_panel_login) ||
      (account.user_type === "parent" && !db.settings.parent_panel_login)
    ) {
      return apiError(403, "portal_disabled", "Portal login is currently disabled");
    }
    account.last_login_at = now();
    audit(account, "login", "user", account.id);
    return HttpResponse.json(issueTokens(account));
  }),

  http.post(`${API}/auth/refresh`, () => {
    const id = sessionStore.get();
    const account = db.accounts.find((a) => a.id === id && a.is_active);
    if (!account)
      return apiError(401, "invalid_refresh_token", "Session expired, please log in again");
    return HttpResponse.json(issueTokens(account));
  }),

  http.post(`${API}/auth/logout`, ({ request }) => {
    const account = currentAccount(request);
    for (const [token, id] of tokens) if (id === account?.id) tokens.delete(token);
    sessionStore.clear();
    if (account) audit(account, "logout", "user", account.id);
    return new HttpResponse(null, { status: 204 });
  }),

  http.get(
    `${API}/auth/me`,
    guard(null, ({ account }) => HttpResponse.json(toMe(account))),
  ),

  http.post(`${API}/auth/password/forgot`, () =>
    HttpResponse.json(
      { message: "If the account exists, a reset link has been sent." },
      { status: 202 },
    ),
  ),

  http.post(`${API}/auth/password/reset`, async ({ request }) => {
    const body = (await request.json()) as { token?: string; new_password?: string };
    if (body.token !== "valid-reset-token-0123456789") {
      return apiError(422, "invalid_reset_token", "This reset link is invalid or has expired");
    }
    return weakPassword(body.new_password) ?? HttpResponse.json({ message: "Password updated." });
  }),

  http.post(
    `${API}/auth/password/change`,
    guard(null, async ({ request, account }) => {
      const body = (await request.json()) as { current_password?: string; new_password?: string };
      if (body.current_password !== account.password) {
        return apiError(422, "invalid_password", "Current password is incorrect", {
          field: "current_password",
        });
      }
      if (body.current_password === body.new_password) {
        return apiError(422, "validation_error", "New password must differ from the current one", {
          field: "new_password",
        });
      }
      const weak = weakPassword(body.new_password);
      if (weak) return weak;
      account.password = body.new_password ?? account.password;
      account.must_change_password = false;
      for (const [token, id] of tokens) if (id === account.id) tokens.delete(token);
      audit(account, "change_password", "user", account.id);
      return HttpResponse.json(issueTokens(account));
    }),
  ),
];

/* ----------------------------------- settings ------------------------------------ */

const settingsHandlers = [
  http.get(`${API}/settings/public`, () => HttpResponse.json(publicSettings())),
  http.get(
    `${API}/settings`,
    guard("general_setting:view", () => HttpResponse.json(db.settings)),
  ),
  http.put(
    `${API}/settings`,
    guard("general_setting:edit", async ({ request, account }) => {
      const body = (await request.json()) as SettingsUpdate;
      if (body.name !== undefined && body.name.trim().length < 2) {
        return apiError(422, "validation_error", "Request validation failed", [
          {
            loc: ["body", "name"],
            msg: "String should have at least 2 characters",
            type: "string_too_short",
          },
        ]);
      }
      const { current_academic_year_id: _ignored, ...rest } = body;
      db.settings = { ...db.settings, ...rest, updated_at: now() };
      audit(account, "update", "school_settings", 1, {
        name: { old: null, new: body.name ?? null },
      });
      return HttpResponse.json(db.settings);
    }),
  ),
  http.get(
    `${API}/settings/modules`,
    guard("module_setting:view", () =>
      HttpResponse.json({
        modules: db.settings.modules,
        student_portal: db.settings.student_portal,
        parent_portal: db.settings.parent_portal,
        updated_at: db.settings.updated_at,
      }),
    ),
  ),
  http.put(
    `${API}/settings/modules`,
    guard("module_setting:edit", async ({ request, account }) => {
      const body = (await request.json()) as ModulesUpdate;
      const blocked = Object.entries(body.modules ?? {}).filter(
        ([key, on]) => !on && db.catalog.some((m) => m.key === key && m.is_core),
      );
      if (blocked.length)
        return apiError(422, "validation_error", "Core modules cannot be disabled", {
          modules: blocked.map(([k]) => k),
        });
      db.settings = {
        ...db.settings,
        modules: { ...db.settings.modules, ...body.modules },
        student_portal: { ...db.settings.student_portal, ...body.student_portal },
        parent_portal: { ...db.settings.parent_portal, ...body.parent_portal },
        updated_at: now(),
      };
      audit(account, "update_modules", "school_settings", 1, null);
      return HttpResponse.json(db.settings);
    }),
  ),
  http.post(
    `${API}/settings/logo`,
    guard("general_setting:edit", async ({ request, account }) => {
      const form = await request.formData();
      const file = form.get("file");
      if (!(file instanceof File)) return apiError(422, "validation_error", "A file is required");
      const id = nextId();
      const url =
        typeof window !== "undefined" ? URL.createObjectURL(file) : `${API}/files/public/${id}`;
      db.settings = { ...db.settings, logo_file_id: id, logo_url: url, updated_at: now() };
      audit(account, "update_logo", "school_settings", 1, null);
      return HttpResponse.json(db.settings);
    }),
  ),
];

/* -------------------------------- academic years --------------------------------- */

const yearRead = (id: number) => db.academicYears.find((y) => y.id === id);

const academicYearHandlers = [
  http.get(
    `${API}/academic-years`,
    guard(["academic_year:view", "academic_year_switch:view"], ({ request }) =>
      paginate(db.academicYears, new URL(request.url), {
        searchFields: ["name"],
        sortable: ["name", "start_date", "end_date"],
        filter: (y, params) =>
          params.get("is_active") === null || String(y.is_active) === params.get("is_active"),
      }),
    ),
  ),
  http.get(
    `${API}/academic-years/current`,
    guard(null, () => {
      const year = db.academicYears.find((y) => y.is_current);
      return year
        ? HttpResponse.json(year)
        : apiError(404, "not_found", "No current academic year");
    }),
  ),
  http.post(
    `${API}/academic-years`,
    guard("academic_year:add", async ({ request, account }) => {
      const body = (await request.json()) as AcademicYearInput;
      if (db.academicYears.some((y) => y.name === body.name)) {
        return apiError(409, "conflict", "An academic year with this name already exists", {
          name: body.name,
        });
      }
      const year = { id: nextId(), ...body, is_current: false };
      db.academicYears.push(year);
      audit(account, "create", "academic_year", year.id, { name: body.name });
      return HttpResponse.json(year, { status: 201 });
    }),
  ),
  http.patch(
    `${API}/academic-years/:id`,
    guard("academic_year:edit", async ({ request, params, account }) => {
      const year = yearRead(paramId(params));
      if (!year) return apiError(404, "not_found", "Academic year not found");
      Object.assign(year, (await request.json()) as Partial<AcademicYearInput>);
      audit(account, "update", "academic_year", year.id);
      return HttpResponse.json(year);
    }),
  ),
  http.delete(
    `${API}/academic-years/:id`,
    guard("academic_year:delete", ({ params, account }) => {
      const year = yearRead(paramId(params));
      if (!year) return apiError(404, "not_found", "Academic year not found");
      if (year.is_current)
        return apiError(409, "conflict", "The current academic year cannot be deleted");
      db.academicYears = db.academicYears.filter((y) => y.id !== year.id);
      audit(account, "delete", "academic_year", year.id);
      return new HttpResponse(null, { status: 204 });
    }),
  ),
  http.post(
    `${API}/academic-years/:id/set-current`,
    guard("academic_year:edit", ({ params, account }) => {
      const year = yearRead(paramId(params));
      if (!year) return apiError(404, "not_found", "Academic year not found");
      if (!year.is_active)
        return apiError(409, "conflict", "An inactive academic year cannot be made current");
      for (const y of db.academicYears) y.is_current = y.id === year.id;
      db.settings.current_academic_year = { id: year.id, name: year.name };
      audit(account, "set_current", "academic_year", year.id);
      return HttpResponse.json(year);
    }),
  ),
];

/* ------------------------------- roles & permissions ----------------------------- */

const findRole = (params: Params) => db.roles.find((r) => r.id === paramId(params));

const roleHandlers = [
  http.get(
    `${API}/permissions`,
    guard("role:view", () => HttpResponse.json(db.catalog)),
  ),
  http.get(
    `${API}/roles`,
    guard(["role:view", "user_account:view"], ({ request }) =>
      paginate(db.roles, new URL(request.url), {
        searchFields: ["name", "description"],
        sortable: ["name", "id"],
      }),
    ),
  ),
  http.get(
    `${API}/roles/options`,
    guard(["role:view", "user_account:view"], ({ request }) =>
      paginate(
        db.roles.map((r) => ({ id: r.id, name: r.name, is_superadmin: r.is_superadmin })),
        new URL(request.url),
        { searchFields: ["name"], sortable: ["name", "id"] },
      ),
    ),
  ),
  http.get(
    `${API}/roles/:id`,
    guard("role:view", ({ params }) => {
      const role = findRole(params);
      return role ? HttpResponse.json(role) : apiError(404, "not_found", "Role not found");
    }),
  ),
  http.post(
    `${API}/roles`,
    guard("role:add", async ({ request, account }) => {
      const body = (await request.json()) as RoleCreate;
      if (db.roles.some((r) => r.name.toLowerCase() === body.name.toLowerCase())) {
        return apiError(409, "conflict", "A role with this name already exists", {
          name: body.name,
        });
      }
      const role = {
        id: nextId(),
        name: body.name,
        description: body.description,
        is_system: false,
        is_superadmin: false,
        is_active: true,
        permissions: [...(body.permissions ?? [])].sort(),
        user_count: 0,
      };
      db.roles.push(role);
      audit(account, "create", "role", role.id, { name: role.name, permissions: role.permissions });
      return HttpResponse.json(role, { status: 201 });
    }),
  ),
  http.patch(
    `${API}/roles/:id`,
    guard("role:edit", async ({ request, params, account }) => {
      const role = findRole(params);
      if (!role) return apiError(404, "not_found", "Role not found");
      if (role.is_superadmin)
        return apiError(409, "conflict", "The superadmin role cannot be modified");
      const body = (await request.json()) as RoleUpdate;
      if (role.is_system && body.name !== undefined && body.name !== role.name) {
        return apiError(409, "conflict", "System roles cannot be renamed");
      }
      Object.assign(role, body);
      audit(account, "update", "role", role.id);
      return HttpResponse.json(role);
    }),
  ),
  http.delete(
    `${API}/roles/:id`,
    guard("role:delete", ({ params, account }) => {
      const role = findRole(params);
      if (!role) return apiError(404, "not_found", "Role not found");
      if (role.is_system) return apiError(409, "conflict", "System roles cannot be deleted");
      if (role.user_count > 0) return apiError(409, "conflict", "This role is assigned to users");
      db.roles = db.roles.filter((r) => r.id !== role.id);
      audit(account, "delete", "role", role.id);
      return new HttpResponse(null, { status: 204 });
    }),
  ),
  http.put(
    `${API}/roles/:id/permissions`,
    guard("role:edit", async ({ request, params, account }) => {
      const role = findRole(params);
      if (!role) return apiError(404, "not_found", "Role not found");
      if (role.is_superadmin)
        return apiError(409, "conflict", "Superadmin permissions cannot be changed");
      const { permissions } = (await request.json()) as { permissions: string[] };
      const valid = new Set(db.catalog.flatMap((m) => m.resources.flatMap((r) => r.permissions)));
      const unknown = permissions.filter((p) => !valid.has(p));
      if (unknown.length)
        return apiError(422, "validation_error", "Unknown permissions", { unknown });
      const before = new Set(role.permissions);
      role.permissions = [...new Set(permissions)].sort();
      audit(account, "update", "role", role.id, {
        added: role.permissions.filter((p) => !before.has(p)),
        removed: [...before].filter((p) => !role.permissions.includes(p)),
      });
      return HttpResponse.json(role);
    }),
  ),
];

/* ------------------------------------- users ------------------------------------- */

const userHandlers = [
  http.get(
    `${API}/users`,
    guard("user_account:view", ({ request }) =>
      paginate(db.accounts.map(toUserAccount), new URL(request.url), {
        searchFields: ["full_name", "username", "email"],
        sortable: ["username", "created_at", "last_login_at", "id"],
        filter: (user, params) => {
          const type = params.get("user_type");
          const roleId = params.get("role_id");
          const active = params.get("is_active");
          if (type && user.user_type !== type) return false;
          if (roleId && user.role?.id !== Number(roleId)) return false;
          if (active !== null && String(user.is_active) !== active) return false;
          return true;
        },
      }),
    ),
  ),
  http.patch(
    `${API}/users/:id`,
    guard("user_account:edit", async ({ request, params, account }) => {
      const target = db.accounts.find((a) => a.id === paramId(params));
      if (!target) return apiError(404, "not_found", "User not found");
      const body = (await request.json()) as UserUpdate;
      if (body.is_active === false && target.id === account.id) {
        return apiError(409, "conflict", "You cannot deactivate your own account");
      }
      if (body.is_active !== undefined) target.is_active = body.is_active;
      if (body.role_id !== undefined) target.role_id = body.role_id;
      if (body.email !== undefined) target.email = body.email;
      audit(account, "update", "user", target.id, {
        is_active: { old: !target.is_active, new: target.is_active },
      });
      return HttpResponse.json(toUserAccount(target));
    }),
  ),
  http.post(
    `${API}/users/:id/password`,
    guard("user_account:edit", async ({ request, params, account }) => {
      const target = db.accounts.find((a) => a.id === paramId(params));
      if (!target) return apiError(404, "not_found", "User not found");
      const body = (await request.json()) as {
        new_password?: string;
        must_change_password?: boolean;
      };
      const weak = weakPassword(body.new_password);
      if (weak) return weak;
      target.password = body.new_password ?? target.password;
      target.must_change_password = body.must_change_password ?? true;
      audit(account, "reset_password", "user", target.id);
      return new HttpResponse(null, { status: 204 });
    }),
  ),
];

/* ---------------------------------- audit logs ----------------------------------- */

const auditHandlers = [
  http.get(
    `${API}/audit-logs`,
    guard("audit_log:view", ({ request }) =>
      paginate(db.auditLogs, new URL(request.url), {
        searchFields: ["entity_type", "entity_id", "actor_label"],
        sortable: ["created_at", "action", "id"],
        filter: (log, params) => {
          const action = params.get("action");
          const entityType = params.get("entity_type");
          const actorId = params.get("actor_user_id");
          const from = params.get("date_from");
          const to = params.get("date_to");
          if (action && log.action !== action) return false;
          if (entityType && log.entity_type !== entityType) return false;
          if (actorId && log.actor_user_id !== Number(actorId)) return false;
          if (from && log.created_at < from) return false;
          if (to && log.created_at > `${to}Z`) return false;
          return true;
        },
      }),
    ),
  ),
];

/* ------------------------------------- files ------------------------------------- */

const fileHandlers = [
  http.post(
    `${API}/files`,
    guard("file:add", async ({ request, account }) => {
      const form = await request.formData();
      const file = form.get("file");
      if (!(file instanceof File)) {
        return apiError(422, "validation_error", "Request validation failed", [
          { loc: ["body", "file"], msg: "Field required", type: "missing" },
        ]);
      }
      const id = nextId();
      const meta = {
        id,
        original_name: file.name,
        content_type: file.type || "application/octet-stream",
        extension: file.name.split(".").pop() ?? "",
        size_bytes: file.size,
        category: String(form.get("category") ?? "general"),
        is_public: false,
        uploaded_by_id: account.id,
        created_at: now(),
      };
      db.files.set(id, meta);
      return HttpResponse.json(meta, { status: 201 });
    }),
  ),
  http.get(
    `${API}/files/:id`,
    guard(null, ({ params }) => {
      const meta = db.files.get(paramId(params));
      return meta ? HttpResponse.json(meta) : apiError(404, "not_found", "File not found");
    }),
  ),
  http.get(
    `${API}/files/:id/signed-url`,
    guard(null, ({ params }) => {
      const id = paramId(params);
      if (!db.files.has(id)) return apiError(404, "not_found", "File not found");
      return HttpResponse.json({
        url: `${API}/files/signed/${id}?expires=0&signature=mock`,
        expires_at: new Date(Date.now() + 300_000).toISOString(),
      });
    }),
  ),
];

export const handlers = [
  ...authHandlers,
  ...settingsHandlers,
  ...academicYearHandlers,
  ...roleHandlers,
  ...userHandlers,
  ...auditHandlers,
  ...fileHandlers,
  ...portalHandlers,
  // Admin module mocks (src/mocks/<module>-handlers.ts; shared helpers in ./module-kit.ts).
  ...studentsHandlers,
  ...academicsHandlers,
  ...attendanceHandlers,
  ...examsHandlers,
  ...feesHandlers,
  ...hrHandlers,
  ...communicationsHandlers,
  ...cmsHandlers,
  ...frontOfficeHandlers,
  ...calendarHandlers,
  ...certificatesHandlers,
  ...onlineExamsHandlers,
  ...chatHandlers,
  ...systemConfigHandlers,
  ...recordsHandlers,
  ...libraryInventoryHandlers,
  ...homeworkHandlers,
  ...lessonPlanHandlers,
  ...downloadsHandlers,
  ...transportHostelHandlers,
];
