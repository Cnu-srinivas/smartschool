/**
 * MSW handlers for the calendar pages (apps/backend/app/modules/calendar): holiday types,
 * annual calendar entries, events, to-dos, the staff feed and the portal calendar.
 * Visibility rules are simplified (every non-private event is visible to staff).
 */
import { http } from "msw";

import type {
  AnnualEntry,
  CalendarEvent,
  FeedItem,
  HolidayType,
  Todo,
} from "@/features/calendar/schemas";

import { db, tokens, type MockAccount } from "./db";
import {
  API,
  apiError,
  body,
  currentYear,
  daysFromToday,
  idParam,
  isoNow,
  json,
  labelRef,
  newId,
  noContent,
  notFound,
  paginate,
  referenceData,
  route,
  scoped,
  today,
} from "./module-kit";

const BASE = `${API}/calendar`;
type Row = Record<string, unknown>;

const state = scoped(() => {
  const types: HolidayType[] = [
    {
      id: 9701,
      name: "Holiday",
      color: "#dc2626",
      counts_as_holiday: true,
      is_active: true,
      sort_order: 1,
      entry_count: 1,
    },
    {
      id: 9702,
      name: "Vacation",
      color: "#2563eb",
      counts_as_holiday: true,
      is_active: true,
      sort_order: 2,
      entry_count: 0,
    },
    {
      id: 9703,
      name: "Activity",
      color: "#16a34a",
      counts_as_holiday: false,
      is_active: true,
      sort_order: 3,
      entry_count: 1,
    },
  ];
  const year = currentYear();
  const entry = (id: number, typeIndex: number, title: string, start: string, end: string) => {
    const t = types[typeIndex] ?? types[0];
    const row: AnnualEntry = {
      id,
      academic_year: { id: year.id, name: year.name },
      holiday_type: {
        id: t?.id ?? 0,
        name: t?.name ?? "",
        color: t?.color ?? "#dc2626",
        counts_as_holiday: t?.counts_as_holiday ?? false,
      },
      title,
      description: null,
      start_date: start,
      end_date: end,
      days: 1,
      audience: "school",
      class_sections: [],
      is_public: false,
      holiday_days: t?.counts_as_holiday ? 1 : 0,
      created_by: "admin",
      created_at: isoNow(),
      updated_at: isoNow(),
    };
    return row;
  };
  const entries = [
    entry(9711, 0, "Founders day", daysFromToday(4), daysFromToday(4)),
    entry(9712, 2, "Science fair", daysFromToday(9), daysFromToday(9)),
  ];
  const events: CalendarEvent[] = [
    {
      id: 9721,
      title: "Staff meeting",
      description: "Monthly review",
      start_date: daysFromToday(1),
      end_date: daysFromToday(1),
      start_time: "15:00:00",
      end_time: "16:00:00",
      color: "#2563eb",
      audience: "staff",
      roles: [],
      class_sections: [],
      created_by: "admin",
      is_mine: true,
      can_edit: true,
      created_at: isoNow(),
      updated_at: isoNow(),
    },
    {
      id: 9722,
      title: "Sports day",
      description: null,
      start_date: daysFromToday(6),
      end_date: daysFromToday(6),
      start_time: null,
      end_time: null,
      color: "#d97706",
      audience: "public",
      roles: [],
      class_sections: [],
      created_by: "admin",
      is_mine: true,
      can_edit: true,
      created_at: isoNow(),
      updated_at: isoNow(),
    },
  ];
  // To-dos are personal: keyed by mock account id.
  const todos = new Map<number, Todo[]>();
  return { types, entries, events, todos };
});

function todosOf(accountId: number): Todo[] {
  const map = state().todos;
  let list = map.get(accountId);
  if (!list) {
    list = [
      {
        id: newId(),
        title: "Prepare the notice board",
        due_date: today(),
        is_done: false,
        done_at: null,
        is_overdue: false,
        created_at: isoNow(),
      },
    ];
    map.set(accountId, list);
  }
  return list;
}

const overlaps = (start: string, end: string, from: string | null, to: string | null) =>
  (!from || end >= from) && (!to || start <= to);

function feedItems(accountId: number, from: string, to: string, portal: boolean): FeedItem[] {
  const holidays: FeedItem[] = state()
    .entries.filter((e) => overlaps(e.start_date, e.end_date, from, to))
    .map((e) => ({
      kind: "holiday",
      id: e.id,
      title: e.title,
      description: e.description,
      start_date: e.start_date,
      end_date: e.end_date,
      start_time: null,
      end_time: null,
      color: e.holiday_type.color,
      audience: e.audience,
      holiday_type: e.holiday_type.name,
      counts_as_holiday: e.holiday_type.counts_as_holiday,
      is_done: null,
      can_edit: !portal,
    }));
  const events: FeedItem[] = state()
    .events.filter((e) => overlaps(e.start_date, e.end_date, from, to))
    .filter((e) => (portal ? ["public", "students"].includes(e.audience) : true))
    .map((e) => ({
      kind: "event",
      id: e.id,
      title: e.title,
      description: e.description,
      start_date: e.start_date,
      end_date: e.end_date,
      start_time: e.start_time,
      end_time: e.end_time,
      color: e.color,
      audience: e.audience,
      holiday_type: null,
      counts_as_holiday: false,
      is_done: null,
      can_edit: !portal && e.can_edit,
    }));
  const todos: FeedItem[] = todosOf(accountId)
    .filter((t) => overlaps(t.due_date, t.due_date, from, to))
    .map((t) => ({
      kind: "todo",
      id: t.id,
      title: t.title,
      description: null,
      start_date: t.due_date,
      end_date: t.due_date,
      start_time: null,
      end_time: null,
      color: "#64748b",
      audience: null,
      holiday_type: null,
      counts_as_holiday: false,
      is_done: t.is_done,
      can_edit: true,
    }));
  return [...holidays, ...events, ...todos];
}

function applyEntry(row: AnnualEntry, input: Row): AnnualEntry {
  const next: AnnualEntry = { ...row, updated_at: isoNow() };
  for (const key of [
    "title",
    "description",
    "start_date",
    "end_date",
    "audience",
    "is_public",
  ] as const) {
    if (key in input) (next as unknown as Row)[key] = input[key];
  }
  if ("holiday_type_id" in input) {
    const t = state().types.find((x) => x.id === Number(input.holiday_type_id));
    if (t)
      next.holiday_type = {
        id: t.id,
        name: t.name,
        color: t.color,
        counts_as_holiday: t.counts_as_holiday,
      };
  }
  if ("class_section_ids" in input)
    next.class_sections = ((input.class_section_ids as number[]) ?? []).map(labelRef);
  next.end_date = next.end_date || next.start_date;
  next.days =
    Math.round((Date.parse(next.end_date) - Date.parse(next.start_date)) / 86_400_000) + 1;
  next.holiday_days = next.holiday_type.counts_as_holiday
    ? next.days * Math.max(next.audience === "school" ? 1 : next.class_sections.length, 1)
    : 0;
  return next;
}

function applyEvent(row: CalendarEvent, input: Row): CalendarEvent {
  const next: CalendarEvent = { ...row, updated_at: isoNow() };
  for (const key of [
    "title",
    "description",
    "start_date",
    "end_date",
    "start_time",
    "end_time",
    "color",
    "audience",
  ] as const) {
    if (key in input) (next as unknown as Row)[key] = input[key];
  }
  if ("role_ids" in input)
    next.roles = ((input.role_ids as number[]) ?? []).map((id) => ({
      id,
      name: db.roles.find((r) => r.id === id)?.name ?? `#${id}`,
    }));
  if ("class_section_ids" in input)
    next.class_sections = ((input.class_section_ids as number[]) ?? []).map(labelRef);
  next.end_date = next.end_date || next.start_date;
  return next;
}

/* ------------------------------------ staff ------------------------------------ */

const staffHandlers = [
  http.get(
    `${BASE}/holiday-types`,
    route(["holiday_type:view", "annual_calendar:view"], ({ url }) =>
      paginate(state().types, url, {
        searchFields: ["name"],
        filter: (row, p) =>
          p.get("is_active") === null || String(row.is_active) === p.get("is_active"),
      }),
    ),
  ),
  http.post(
    `${BASE}/holiday-types`,
    route("holiday_type:add", async ({ request }) => {
      const input = await body<Row>(request);
      const row = { ...(input as unknown as HolidayType), id: newId(), entry_count: 0 };
      state().types.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${BASE}/holiday-types/:id`,
    route("holiday_type:edit", async ({ request, params }) => {
      const row = state().types.find((t) => t.id === idParam(params));
      if (!row) return notFound("Holiday type");
      Object.assign(row, await body(request));
      return json(row);
    }),
  ),
  http.delete(
    `${BASE}/holiday-types/:id`,
    route("holiday_type:delete", ({ params }) => {
      const list = state().types;
      const index = list.findIndex((t) => t.id === idParam(params));
      const row = list[index];
      if (!row) return notFound("Holiday type");
      if (state().entries.some((e) => e.holiday_type.id === row.id))
        return apiError(409, "in_use", "This holiday type is used by calendar entries");
      list.splice(index, 1);
      return noContent();
    }),
  ),
  http.get(
    `${BASE}/annual-entries`,
    route("annual_calendar:view", ({ url }) =>
      paginate(state().entries, url, {
        searchFields: ["title"],
        filter: (row, p) =>
          (!p.get("holiday_type_id") || row.holiday_type.id === Number(p.get("holiday_type_id"))) &&
          overlaps(row.start_date, row.end_date, p.get("date_from"), p.get("date_to")),
      }),
    ),
  ),
  http.post(
    `${BASE}/annual-entries`,
    route("annual_calendar:add", async ({ request }) => {
      const base = state().entries[0];
      if (!base) return notFound();
      const row = applyEntry({ ...base, id: newId(), created_at: isoNow() }, await body(request));
      state().entries.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${BASE}/annual-entries/:id`,
    route("annual_calendar:edit", async ({ request, params }) => {
      const list = state().entries;
      const index = list.findIndex((e) => e.id === idParam(params));
      const row = list[index];
      if (!row) return notFound("Calendar entry");
      list[index] = applyEntry(row, await body(request));
      return json(list[index]);
    }),
  ),
  http.delete(
    `${BASE}/annual-entries/:id`,
    route("annual_calendar:delete", ({ params }) => {
      const list = state().entries;
      const index = list.findIndex((e) => e.id === idParam(params));
      if (index < 0) return notFound("Calendar entry");
      list.splice(index, 1);
      return noContent();
    }),
  ),
  http.get(
    `${BASE}/options/class-sections`,
    route(["annual_calendar:view", "calendar_todo:view"], ({ url }) =>
      paginate(
        referenceData().classSections.map((cs) => ({ id: cs.id, label: cs.label })),
        url,
        { searchFields: ["label"] },
      ),
    ),
  ),
  http.get(
    `${BASE}/options/roles`,
    route("calendar_todo:view", ({ url }) =>
      paginate(
        db.roles.map((r) => ({ id: r.id, name: r.name })),
        url,
        { searchFields: ["name"] },
      ),
    ),
  ),
  http.get(
    `${BASE}/feed`,
    route("calendar_todo:view", ({ url, account }) => {
      const start = url.searchParams.get("start") ?? today();
      const end = url.searchParams.get("end") ?? today();
      return json({ start, end, items: feedItems(account.id, start, end, false) });
    }),
  ),
  http.get(
    `${BASE}/events`,
    route("calendar_todo:view", ({ url }) =>
      paginate(state().events, url, { searchFields: ["title", "description"] }),
    ),
  ),
  http.get(
    `${BASE}/events/:id`,
    route("calendar_todo:view", ({ params }) => {
      const row = state().events.find((e) => e.id === idParam(params));
      return row ? json(row) : notFound("Event");
    }),
  ),
  http.post(
    `${BASE}/events`,
    route("calendar_todo:add", async ({ request }) => {
      const base = state().events[0];
      if (!base) return notFound();
      const row = applyEvent(
        { ...base, id: newId(), roles: [], class_sections: [], created_at: isoNow() },
        await body(request),
      );
      state().events.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${BASE}/events/:id`,
    route("calendar_todo:edit", async ({ request, params }) => {
      const list = state().events;
      const index = list.findIndex((e) => e.id === idParam(params));
      const row = list[index];
      if (!row) return notFound("Event");
      list[index] = applyEvent(row, await body(request));
      return json(list[index]);
    }),
  ),
  http.delete(
    `${BASE}/events/:id`,
    route("calendar_todo:delete", ({ params }) => {
      const list = state().events;
      const index = list.findIndex((e) => e.id === idParam(params));
      if (index < 0) return notFound("Event");
      list.splice(index, 1);
      return noContent();
    }),
  ),
];

/* ------------------------------------ to-dos ----------------------------------- */

function todoHandlers(
  base: string,
  guard: (
    fn: (args: {
      request: Request;
      url: URL;
      params: Row;
      account: MockAccount;
    }) => Response | Promise<Response>,
    action: "view" | "add" | "edit" | "delete",
  ) => ReturnType<typeof route>,
) {
  return [
    http.get(
      base,
      guard(({ url, account }) => {
        const status = url.searchParams.get("status") ?? "all";
        return paginate(
          todosOf(account.id).map((t) => ({
            ...t,
            is_overdue: !t.is_done && t.due_date < today(),
          })),
          url,
          { filter: (t) => status === "all" || (status === "done") === t.is_done },
        );
      }, "view"),
    ),
    http.post(
      base,
      guard(async ({ request, account }) => {
        const input = await body<Row>(request);
        if (!input.title) return apiError(422, "validation_error", "Title is required");
        const row: Todo = {
          id: newId(),
          title: String(input.title),
          due_date: String(input.due_date ?? today()),
          is_done: false,
          done_at: null,
          is_overdue: false,
          created_at: isoNow(),
        };
        todosOf(account.id).push(row);
        return json(row, 201);
      }, "add"),
    ),
    http.patch(
      `${base}/:id`,
      guard(async ({ request, params, account }) => {
        const row = todosOf(account.id).find((t) => t.id === Number(params.id));
        if (!row) return notFound("To-do");
        const input = await body<Row>(request);
        Object.assign(row, input);
        if ("is_done" in input) row.done_at = row.is_done ? isoNow() : null;
        return json(row);
      }, "edit"),
    ),
    http.delete(
      `${base}/:id`,
      guard(({ params, account }) => {
        const list = todosOf(account.id);
        const index = list.findIndex((t) => t.id === Number(params.id));
        if (index < 0) return notFound("To-do");
        list.splice(index, 1);
        return noContent();
      }, "delete"),
    ),
  ];
}

/* ------------------------------------ portal ----------------------------------- */

function portalAccount(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

function ownedStudentIds(user: MockAccount): number[] {
  if (user.user_type === "student") return user.student_id ? [user.student_id] : [];
  if (user.user_type === "parent") return user.children.map((c) => c.student_id);
  return [];
}

/** Portal guard: a student/parent account (staff get 403). */
function portal(
  fn: (args: {
    request: Request;
    url: URL;
    params: Row;
    account: MockAccount;
  }) => Response | Promise<Response>,
) {
  return async ({ request, params }: { request: Request; params: Row }) => {
    const account = portalAccount(request);
    if (!account) return apiError(401, "unauthorized", "Authentication required");
    if (account.user_type === "staff")
      return apiError(403, "permission_denied", "Student or parent account required");
    return fn({ request, url: new URL(request.url), params, account });
  };
}

const portalHandlers = [
  http.get(
    `${API}/portal/students/:sid/calendar`,
    portal(({ url, params, account }) => {
      const sid = Number(params.sid);
      if (!ownedStudentIds(account).includes(sid)) return notFound("Student");
      const start = url.searchParams.get("start") ?? today();
      const end = url.searchParams.get("end") ?? today();
      return json({ start, end, items: feedItems(account.id, start, end, true) });
    }),
  ),
  ...todoHandlers(`${API}/portal/calendar/todos`, (fn) => portal(fn)),
];

export const calendarHandlers = [
  ...staffHandlers,
  ...todoHandlers(`${BASE}/todos`, (fn, action) =>
    route(`calendar_todo:${action}`, ({ request, url, params, account }) =>
      fn({ request, url, params: params as Row, account }),
    ),
  ),
  ...portalHandlers,
];
