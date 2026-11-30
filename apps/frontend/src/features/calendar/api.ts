import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  AnnualEntry,
  AnnualEntryListParams,
  CalendarEvent,
  CalendarFeed,
  HolidayType,
  Todo,
  TodoListParams,
} from "./schemas";

type Body = Record<string, unknown>;

/* ------------------------------------ Keys ------------------------------------ */

export const calendarKeys = {
  all: ["calendar"] as const,
  holidayTypes: (params: ListParams & { is_active?: boolean }) =>
    [...calendarKeys.all, "holiday-types", params] as const,
  entries: (params: AnnualEntryListParams) => [...calendarKeys.all, "entries", params] as const,
  feed: (start: string, end: string) => [...calendarKeys.all, "feed", start, end] as const,
  event: (id: number) => [...calendarKeys.all, "event", id] as const,
  todos: (params: TodoListParams) => [...calendarKeys.all, "todos", params] as const,
  portal: () => [...calendarKeys.all, "portal"] as const,
  portalFeed: (studentId: number, start: string, end: string) =>
    [...calendarKeys.portal(), "feed", studentId, start, end] as const,
  portalTodos: (params: TodoListParams) => [...calendarKeys.portal(), "todos", params] as const,
};

/* ---------------------------------- Fetchers ---------------------------------- */

export const calendarApi = {
  holidayTypes: (params: ListParams & { is_active?: boolean }) =>
    api.get<Page<HolidayType>>("/calendar/holiday-types", { query: { ...params } }),
  createHolidayType: (body: Body) => api.post<HolidayType>("/calendar/holiday-types", body),
  updateHolidayType: (id: number, body: Body) =>
    api.patch<HolidayType>(`/calendar/holiday-types/${id}`, body),
  deleteHolidayType: (id: number) => api.delete(`/calendar/holiday-types/${id}`),

  entries: (params: AnnualEntryListParams) =>
    api.get<Page<AnnualEntry>>("/calendar/annual-entries", { query: { ...params } }),
  createEntry: (body: Body) => api.post<AnnualEntry>("/calendar/annual-entries", body),
  updateEntry: (id: number, body: Body) =>
    api.patch<AnnualEntry>(`/calendar/annual-entries/${id}`, body),
  deleteEntry: (id: number) => api.delete(`/calendar/annual-entries/${id}`),

  feed: (start: string, end: string) =>
    api.get<CalendarFeed>("/calendar/feed", { query: { start, end } }),
  event: (id: number) => api.get<CalendarEvent>(`/calendar/events/${id}`),
  createEvent: (body: Body) => api.post<CalendarEvent>("/calendar/events", body),
  updateEvent: (id: number, body: Body) => api.patch<CalendarEvent>(`/calendar/events/${id}`, body),
  deleteEvent: (id: number) => api.delete(`/calendar/events/${id}`),

  todos: (params: TodoListParams) =>
    api.get<Page<Todo>>("/calendar/todos", { query: { ...params } }),
  createTodo: (body: Body) => api.post<Todo>("/calendar/todos", body),
  updateTodo: (id: number, body: Body) => api.patch<Todo>(`/calendar/todos/${id}`, body),
  deleteTodo: (id: number) => api.delete(`/calendar/todos/${id}`),

  portalFeed: (studentId: number, start: string, end: string) =>
    api.get<CalendarFeed>(`/portal/students/${studentId}/calendar`, { query: { start, end } }),
  portalTodos: (params: TodoListParams) =>
    api.get<Page<Todo>>("/portal/calendar/todos", { query: { ...params } }),
  portalCreateTodo: (body: Body) => api.post<Todo>("/portal/calendar/todos", body),
  portalUpdateTodo: (id: number, body: Body) =>
    api.patch<Todo>(`/portal/calendar/todos/${id}`, body),
  portalDeleteTodo: (id: number) => api.delete(`/portal/calendar/todos/${id}`),
};

/** The to-do endpoints of one panel (staff or portal), so the to-do list is shared. */
export interface TodoApi {
  key: (params: TodoListParams) => readonly unknown[];
  list: (params: TodoListParams) => Promise<Page<Todo>>;
  create: (body: Body) => Promise<Todo>;
  update: (id: number, body: Body) => Promise<Todo>;
  remove: (id: number) => Promise<unknown>;
}

export const staffTodoApi: TodoApi = {
  key: calendarKeys.todos,
  list: calendarApi.todos,
  create: calendarApi.createTodo,
  update: calendarApi.updateTodo,
  remove: calendarApi.deleteTodo,
};

export const portalTodoApi: TodoApi = {
  key: calendarKeys.portalTodos,
  list: calendarApi.portalTodos,
  create: calendarApi.portalCreateTodo,
  update: calendarApi.portalUpdateTodo,
  remove: calendarApi.portalDeleteTodo,
};

/* ------------------------------------ Hooks ------------------------------------ */

/** Mutation that refreshes every calendar query (feeds, lists, to-dos) on success. */
export function useCalendarMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: calendarKeys.all }),
  });
}

export function useHolidayTypes(params: ListParams & { is_active?: boolean }) {
  return useQuery({
    queryKey: calendarKeys.holidayTypes(params),
    queryFn: () => calendarApi.holidayTypes(params),
    placeholderData: keepPreviousData,
  });
}

export function useAnnualEntries(params: AnnualEntryListParams) {
  return useQuery({
    queryKey: calendarKeys.entries(params),
    queryFn: () => calendarApi.entries(params),
    placeholderData: keepPreviousData,
  });
}

export function useCalendarFeed(start: string, end: string) {
  return useQuery({
    queryKey: calendarKeys.feed(start, end),
    queryFn: () => calendarApi.feed(start, end),
    placeholderData: keepPreviousData,
  });
}

export function useCalendarEvent(id: number | null) {
  return useQuery({
    queryKey: calendarKeys.event(id ?? 0),
    queryFn: () => calendarApi.event(id ?? 0),
    enabled: id !== null,
  });
}

export function usePortalCalendarFeed(studentId: number, start: string, end: string) {
  return useQuery({
    queryKey: calendarKeys.portalFeed(studentId, start, end),
    queryFn: () => calendarApi.portalFeed(studentId, start, end),
    placeholderData: keepPreviousData,
  });
}

export function useTodos(todoApi: TodoApi, params: TodoListParams) {
  return useQuery({
    queryKey: todoApi.key(params),
    queryFn: () => todoApi.list(params),
    placeholderData: keepPreviousData,
  });
}
