import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/calendar/schemas.py. */

export type EntryAudience = "school" | "class_sections";
export type EventAudience =
  "private" | "public" | "staff" | "roles" | "students" | "class_sections";
export type CalendarItemKind = "event" | "holiday" | "todo";
export type TodoStatus = "open" | "done" | "all";

export const EVENT_AUDIENCES: readonly EventAudience[] = [
  "private",
  "public",
  "staff",
  "roles",
  "students",
  "class_sections",
];

export interface CalendarRef {
  id: number;
  name: string;
}
export interface ClassSectionRef {
  id: number;
  label: string;
}

/** CalendarHolidayTypeRead */
export interface HolidayType {
  id: number;
  name: string;
  color: string;
  counts_as_holiday: boolean;
  is_active: boolean;
  sort_order: number;
  entry_count: number;
}

export interface HolidayTypeBrief {
  id: number;
  name: string;
  color: string;
  counts_as_holiday: boolean;
}

/** CalendarAnnualEntryRead */
export interface AnnualEntry {
  id: number;
  academic_year: CalendarRef;
  holiday_type: HolidayTypeBrief;
  title: string;
  description: string | null;
  start_date: string;
  end_date: string;
  days: number;
  audience: EntryAudience;
  class_sections: ClassSectionRef[];
  is_public: boolean;
  holiday_days: number;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

/** Sortable: start_date, end_date, title, created_at. */
export interface AnnualEntryListParams extends ListParams {
  holiday_type_id?: number;
  date_from?: string;
  date_to?: string;
  class_section_id?: number;
}

/** CalendarEventRead */
export interface CalendarEvent {
  id: number;
  title: string;
  description: string | null;
  start_date: string;
  end_date: string;
  start_time: string | null;
  end_time: string | null;
  color: string;
  audience: EventAudience;
  roles: CalendarRef[];
  class_sections: ClassSectionRef[];
  created_by: string | null;
  is_mine: boolean;
  can_edit: boolean;
  created_at: string;
  updated_at: string;
}

/** CalendarTodoRead */
export interface Todo {
  id: number;
  title: string;
  due_date: string;
  is_done: boolean;
  done_at: string | null;
  is_overdue: boolean;
  created_at: string;
}

export interface TodoListParams extends ListParams {
  status?: TodoStatus;
  date_from?: string;
  date_to?: string;
}

/** CalendarFeedItem */
export interface FeedItem {
  kind: CalendarItemKind;
  id: number;
  title: string;
  description: string | null;
  start_date: string;
  end_date: string;
  start_time: string | null;
  end_time: string | null;
  color: string;
  audience: string | null;
  holiday_type: string | null;
  counts_as_holiday: boolean;
  is_done: boolean | null;
  can_edit: boolean;
}

export interface CalendarFeed {
  start: string;
  end: string;
  items: FeedItem[];
}

/* ----------------------------------- Forms ----------------------------------- */

const COLOR_RE = /^#[0-9a-fA-F]{6}$/;
const requiredText = (max: number) => z.string().trim().min(1, "required").max(max, "too_long");
const text = (max: number) => z.string().trim().max(max, "too_long");
const requiredDate = z.string({ message: "required" }).min(1, "required");
const color = z.string().regex(COLOR_RE, "required");

export const holidayTypeFormSchema = z.object({
  name: requiredText(100),
  color,
  counts_as_holiday: z.boolean(),
  is_active: z.boolean(),
  sort_order: z.number({ message: "invalid_number" }).int().min(0).max(1000),
});
export type HolidayTypeFormValues = z.infer<typeof holidayTypeFormSchema>;

export const annualEntryFormSchema = z
  .object({
    holiday_type_id: z.number({ message: "required" }).int().positive("required"),
    title: requiredText(150),
    description: text(5000),
    start_date: requiredDate,
    end_date: z.string().nullable(),
    audience: z.enum(["school", "class_sections"]),
    class_section_ids: z.array(z.number().int().positive()),
    is_public: z.boolean(),
  })
  .refine((v) => !v.end_date || v.end_date >= v.start_date, {
    path: ["end_date"],
    message: "end_before_start",
  })
  .refine((v) => v.audience !== "class_sections" || v.class_section_ids.length > 0, {
    path: ["class_section_ids"],
    message: "required",
  });
export type AnnualEntryFormValues = z.infer<typeof annualEntryFormSchema>;

export const eventFormSchema = z
  .object({
    title: requiredText(200),
    description: text(5000),
    start_date: requiredDate,
    end_date: z.string().nullable(),
    all_day: z.boolean(),
    start_time: z.string(),
    end_time: z.string(),
    color,
    audience: z.enum(["private", "public", "staff", "roles", "students", "class_sections"]),
    role_ids: z.array(z.number().int().positive()),
    class_section_ids: z.array(z.number().int().positive()),
  })
  .refine((v) => !v.end_date || v.end_date >= v.start_date, {
    path: ["end_date"],
    message: "end_before_start",
  })
  .refine((v) => v.all_day || v.start_time !== "", { path: ["start_time"], message: "required" })
  .refine((v) => v.all_day || v.end_time !== "", { path: ["end_time"], message: "required" })
  .refine(
    (v) =>
      v.all_day ||
      (v.end_date && v.end_date > v.start_date) ||
      !v.start_time ||
      !v.end_time ||
      v.end_time >= v.start_time,
    { path: ["end_time"], message: "end_before_start" },
  )
  .refine((v) => v.audience !== "roles" || v.role_ids.length > 0, {
    path: ["role_ids"],
    message: "required",
  })
  .refine((v) => v.audience !== "class_sections" || v.class_section_ids.length > 0, {
    path: ["class_section_ids"],
    message: "required",
  });
export type EventFormValues = z.infer<typeof eventFormSchema>;

/** Form → POST/PATCH body (targets only for their audience; empty times = all day). */
export function eventBody(values: EventFormValues): Record<string, unknown> {
  return {
    title: values.title,
    description: values.description || null,
    start_date: values.start_date,
    end_date: values.end_date || values.start_date,
    start_time: values.all_day ? null : values.start_time,
    end_time: values.all_day ? null : values.end_time,
    color: values.color,
    audience: values.audience,
    role_ids: values.audience === "roles" ? values.role_ids : [],
    class_section_ids: values.audience === "class_sections" ? values.class_section_ids : [],
  };
}

export const todoFormSchema = z.object({
  title: requiredText(200),
  due_date: requiredDate,
});
export type TodoFormValues = z.infer<typeof todoFormSchema>;

/** Colour swatches offered in the event / holiday type forms. */
export const COLOR_SWATCHES = [
  "#2563eb",
  "#16a34a",
  "#dc2626",
  "#d97706",
  "#7c3aed",
  "#db2777",
  "#0891b2",
  "#475569",
] as const;
