/**
 * Shared helpers + reference data for the admin module mocks (`*-handlers.ts`).
 *
 * State is created lazily per mock db instance (a WeakMap keyed by `db`), so `resetMockDb()`
 * (after every test) resets the module data too. The data is deliberately small but shaped
 * exactly like the backend responses (types come from the feature schemas).
 */
import { http, HttpResponse, delay, type HttpResponseResolver } from "msw";

import type { ClassSectionOption, StaffOption, Subject } from "@/features/academics/schemas";
import { env } from "@/lib/env";

import { db, toMe, tokens, type MockAccount, type MockDb } from "./db";

export const API = env.NEXT_PUBLIC_API_URL;
const LATENCY_MS = env.NEXT_PUBLIC_API_MOCKING === "enabled" ? 150 : 0;

/* Same semantics as the helpers in ./handlers.ts (kept separate to avoid an import cycle). */

export type Params = Record<string, string | readonly string[] | undefined>;

export function apiError(status: number, code: string, message: string, details?: unknown) {
  return HttpResponse.json({ error: { code, message, details: details ?? null } }, { status });
}

function currentAccount(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

/** Requires a signed-in **staff** user holding ANY of the permissions (null = none needed). */
export function guard(
  permissions: string | readonly string[] | null,
  handler: (args: {
    request: Request;
    params: Params;
    account: MockAccount;
  }) => Response | Promise<Response>,
): HttpResponseResolver {
  return async ({ request, params }) => {
    await delay(LATENCY_MS);
    const account = currentAccount(request);
    if (!account) return apiError(401, "unauthorized", "Authentication required");
    const me = toMe(account);
    const required =
      permissions === null ? [] : typeof permissions === "string" ? [permissions] : permissions;
    const denied =
      account.user_type !== "staff" ||
      (required.length > 0 &&
        !me.role?.is_superadmin &&
        !required.some((p) => me.permissions.includes(p)));
    if (denied) {
      return apiError(
        403,
        "permission_denied",
        "You do not have permission to perform this action",
      );
    }
    return handler({ request, params: params as Params, account });
  };
}

/** `?page=&size=&sort=&q=` over an array (see backend core/pagination.py). */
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
  if (q && searchFields.length > 0) {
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
    result = [...result].sort((a, b) => {
      const av = (a as Record<keyof T, unknown>)[field];
      const bv = (b as Record<keyof T, unknown>)[field];
      const cmp = String(av ?? "").localeCompare(String(bv ?? ""), undefined, { numeric: true });
      return desc ? -cmp : cmp;
    });
  }
  void sortable;
  const start = (page - 1) * size;
  return HttpResponse.json({
    items: result.slice(start, start + size),
    total: result.length,
    page,
    size,
    pages: Math.max(1, Math.ceil(result.length / size)),
  });
}

/* ------------------------------------ state ------------------------------------ */

/** `scoped(init)()` returns this mock db instance's state (re-created after a reset). */
export function scoped<T>(init: () => T): () => T {
  const cache = new WeakMap<MockDb, T>();
  return () => {
    let value = cache.get(db);
    if (value === undefined) {
      value = init();
      cache.set(db, value);
    }
    return value;
  };
}

let seq = 90_000;
/** Ids for rows created by module mocks (kept apart from the foundation mock ids). */
export const newId = () => ++seq;
export const isoNow = () => new Date().toISOString();
export const today = () => new Date().toISOString().slice(0, 10);
export function daysFromToday(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}
export const money = (n: number) => n.toFixed(2);

export function currentYear() {
  return db.academicYears.find((y) => y.is_current) ?? must(db.academicYears[0]);
}

/* ------------------------------------ handlers ---------------------------------- */

type Resolver = (args: {
  request: Request;
  params: Params;
  account: MockAccount;
  url: URL;
}) => Response | Promise<Response>;

/** `guard` + parsed URL. `perm` null = any signed-in user. */
export function route(perm: string | readonly string[] | null, fn: Resolver): HttpResponseResolver {
  return guard(perm, ({ request, params, account }) =>
    fn({ request, params, account, url: new URL(request.url) }),
  );
}

export const json = <T>(body: T, status = 200) => HttpResponse.json(body as object, { status });
export const noContent = () => new HttpResponse(null, { status: 204 });
export const notFound = (what = "Record") => apiError(404, "not_found", `${what} not found`);
export const idParam = (params: Params, key = "id") => Number(params[key]);

export async function body<T = Record<string, unknown>>(request: Request): Promise<T> {
  try {
    return (await request.json()) as T;
  } catch {
    return {} as T;
  }
}

/** A tiny PDF / CSV so download buttons work in mock mode. */
export function fileResponse(kind: "pdf" | "csv", filename: string, content?: string) {
  const text =
    content ??
    (kind === "pdf"
      ? "%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
      : "column_a,column_b\nvalue,1\n");
  return new HttpResponse(text, {
    headers: {
      "Content-Type": kind === "pdf" ? "application/pdf" : "text/csv; charset=utf-8",
      "Content-Disposition": `attachment; filename="${filename}"`,
    },
  });
}

interface CrudOptions<T extends { id: number }> {
  perm: {
    view: string | readonly string[];
    add?: string | readonly string[];
    edit?: string | readonly string[];
    delete?: string | readonly string[];
  };
  searchFields?: (keyof T)[];
  sortable?: (keyof T)[];
  filter?: (row: T, params: URLSearchParams) => boolean;
  create?: (input: Record<string, unknown>) => T;
  update?: (row: T, input: Record<string, unknown>) => T;
}

/** List (paginated) / get / create / patch / delete over an in-memory collection. */
export function crud<T extends { id: number }>(
  path: string,
  rows: () => T[],
  options: CrudOptions<T>,
) {
  const base = `${API}${path}`;
  const handlers = [
    http.get(
      base,
      route(options.perm.view, ({ url }) =>
        paginate(rows(), url, {
          searchFields: options.searchFields,
          sortable: options.sortable ?? (["id"] as (keyof T)[]),
          filter: options.filter,
        }),
      ),
    ),
    http.get(
      `${base}/:id`,
      route(options.perm.view, ({ params }) => {
        const row = rows().find((r) => r.id === idParam(params));
        return row ? json(row) : notFound();
      }),
    ),
  ];
  if (options.perm.add) {
    handlers.push(
      http.post(
        base,
        route(options.perm.add, async ({ request }) => {
          const input = await body(request);
          const row = options.create
            ? options.create(input)
            : ({ ...input, id: newId() } as unknown as T);
          rows().push(row);
          return json(row, 201);
        }),
      ),
    );
  }
  if (options.perm.edit) {
    handlers.push(
      http.patch(
        `${base}/:id`,
        route(options.perm.edit, async ({ request, params }) => {
          const list = rows();
          const index = list.findIndex((r) => r.id === idParam(params));
          if (index < 0) return notFound();
          const input = await body(request);
          const next = options.update
            ? options.update(must(list[index]), input)
            : ({ ...must(list[index]), ...input } as T);
          list[index] = next;
          return json(next);
        }),
      ),
    );
  }
  if (options.perm.delete) {
    handlers.push(
      http.delete(
        `${base}/:id`,
        route(options.perm.delete, ({ params }) => {
          const list = rows();
          const index = list.findIndex((r) => r.id === idParam(params));
          if (index < 0) return notFound();
          list.splice(index, 1);
          return noContent();
        }),
      ),
    );
  }
  return handlers;
}

/* ------------------------------- reference data ------------------------------- */

const CLASSES = ["Class 1", "Class 2", "Class 3", "Class 4", "Class 5"];
const SECTIONS = ["A", "B"];

export const referenceData = scoped(() => {
  const classSections: ClassSectionOption[] = [];
  CLASSES.forEach((className, ci) =>
    SECTIONS.forEach((sectionName, si) =>
      classSections.push({
        id: 100 + ci * 10 + si,
        class_id: ci + 1,
        section_id: si + 1,
        class_name: className,
        section_name: sectionName,
        label: `${className} - ${sectionName}`,
        is_active: true,
      }),
    ),
  );
  const subjects: Subject[] = [
    { id: 201, name: "Mathematics", code: "MATH", type: "theory", is_active: true },
    { id: 202, name: "English", code: "ENG", type: "theory", is_active: true },
    { id: 203, name: "Science", code: "SCI", type: "theory", is_active: true },
    { id: 204, name: "Science Lab", code: "SCI-L", type: "practical", is_active: true },
    { id: 205, name: "Social Studies", code: "SST", type: "theory", is_active: true },
  ];
  const staff: StaffOption[] = db.accounts
    .filter((a) => a.user_type === "staff" && a.staff_id !== null)
    .map((a) => ({
      id: must(a.staff_id),
      employee_id: `EMP${String(a.staff_id).padStart(4, "0")}`,
      full_name: a.full_name,
      is_active: a.is_active,
    }));
  return { classSections, subjects, staff };
});

export function classSection(id: number | null | undefined): ClassSectionOption | undefined {
  return referenceData().classSections.find((cs) => cs.id === id);
}

export function labelRef(id: number) {
  const cs = classSection(id);
  return { id, label: cs?.label ?? `#${id}` };
}

const FIRST = ["Aisha", "Omar", "Layla", "Karim", "Sara", "Yusuf", "Mina", "Adam", "Noor", "Zain"];
const LAST = ["Khan", "Haddad", "Sharma", "Garcia", "Cohen", "Ali", "Patel", "Nasser"];

export interface MockPupil {
  id: number;
  enrollment_id: number;
  admission_no: string;
  first_name: string;
  last_name: string;
  full_name: string;
  gender: "male" | "female";
  date_of_birth: string;
  class_section_id: number;
  roll_no: string;
  guardian_id: number;
  guardian_name: string;
  guardian_phone: string;
  email: string | null;
  is_active: boolean;
}

/** Students shared by the student, attendance, exams and fees mocks. */
export const pupils = scoped(() => {
  const rows: MockPupil[] = [];
  const sections = referenceData().classSections;
  for (let i = 0; i < 24; i++) {
    const first = must(FIRST[i % FIRST.length]);
    const last = must(LAST[(i * 3) % LAST.length]);
    const cs = must(sections[i % 4]);
    rows.push({
      id: 101 + i,
      enrollment_id: 5001 + i,
      admission_no: `ADM${String(1001 + i)}`,
      first_name: first,
      last_name: last,
      full_name: `${first} ${last}`,
      gender: i % 2 === 0 ? "female" : "male",
      date_of_birth: `201${i % 8}-0${(i % 9) + 1}-1${i % 9}`,
      class_section_id: cs.id,
      roll_no: String(Math.floor(i / 4) + 1),
      guardian_id: 301 + Math.floor(i / 2),
      guardian_name: `Mr. ${last}`,
      guardian_phone: `+1555010${String(i).padStart(2, "0")}`,
      email: i % 3 === 0 ? `${first.toLowerCase()}${i}@school.test` : null,
      is_active: i !== 23,
    });
  }
  return rows;
});

/** Non-null helper for fixture lookups (fails loudly instead of `!`). */
export function must<T>(value: T | null | undefined): T {
  if (value === null || value === undefined) throw new Error("Mock fixture is missing");
  return value;
}
