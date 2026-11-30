import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/academics/schemas.py */

export type SubjectType = "theory" | "practical";

export interface Section {
  id: number;
  name: string;
  is_active: boolean;
}

export interface ClassSectionBrief {
  class_section_id: number;
  section_id: number;
  name: string;
  is_active: boolean;
}

export interface SchoolClass {
  id: number;
  name: string;
  sort_order: number;
  is_active: boolean;
  sections: ClassSectionBrief[];
}

export interface ClassSectionOption {
  id: number;
  class_id: number;
  section_id: number;
  class_name: string;
  section_name: string;
  label: string;
  is_active: boolean;
}

export interface Subject {
  id: number;
  name: string;
  code: string | null;
  type: SubjectType;
  is_active: boolean;
}

export interface LabelRef {
  id: number;
  label: string;
}

export interface SubjectGroup {
  id: number;
  name: string;
  description: string | null;
  academic_year_id: number;
  subjects: Subject[];
  class_sections: LabelRef[];
}

export interface StaffOption {
  id: number;
  employee_id: string;
  full_name: string;
  is_active: boolean;
}

export interface ClassTeacher {
  id: number;
  academic_year_id: number;
  class_section: LabelRef;
  staff: StaffOption;
}

export interface TimetableEntry {
  id: number;
  academic_year_id: number;
  class_section: LabelRef;
  day_of_week: number;
  start_time: string; // "HH:MM:SS"
  end_time: string;
  subject: Subject;
  staff: StaffOption | null;
  room: string | null;
}

export interface Timetable {
  academic_year_id: number;
  class_section: LabelRef | null;
  staff: StaffOption | null;
  entries: TimetableEntry[];
}

/** Body item of PUT /timetables/class/{id}. */
export interface TimetableEntryInput {
  id?: number | null;
  day_of_week: number;
  start_time: string;
  end_time: string;
  subject_id: number;
  staff_id: number | null;
  room: string | null;
}

export interface TimetableConflict {
  type: "class_overlap" | "teacher_double_booked" | "room_double_booked";
  index: number;
  message: string;
}

export interface ActiveListParams extends ListParams {
  is_active?: boolean;
}

export interface SubjectListParams extends ActiveListParams {
  type?: SubjectType;
}

export interface ClassTeacherListParams extends ListParams {
  class_section_id?: number;
  staff_id?: number;
}

/* ------------------------------------------ forms ------------------------------------------ */

export const sectionFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(50, "too_long"),
  is_active: z.boolean(),
});
export type SectionFormValues = z.infer<typeof sectionFormSchema>;

export const classFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(50, "too_long"),
  sort_order: z.number().int().min(0).max(10000),
  is_active: z.boolean(),
  section_ids: z.array(z.number().int().positive()),
});
export type ClassFormValues = z.infer<typeof classFormSchema>;

export const subjectFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  code: z.string().trim().max(30, "too_long"),
  type: z.enum(["theory", "practical"]),
  is_active: z.boolean(),
});
export type SubjectFormValues = z.infer<typeof subjectFormSchema>;

export const subjectGroupFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  description: z.string().trim().max(2000, "too_long"),
  subject_ids: z.array(z.number().int().positive()).min(1, "required"),
  class_section_ids: z.array(z.number().int().positive()).min(1, "required"),
});
export type SubjectGroupFormValues = z.infer<typeof subjectGroupFormSchema>;

export const classTeacherFormSchema = z.object({
  class_section_id: z.number({ error: "required" }).int().positive("required"),
  staff_id: z.number({ error: "required" }).int().positive("required"),
});
export type ClassTeacherFormValues = z.infer<typeof classTeacherFormSchema>;

const TIME_RE = /^\d{2}:\d{2}$/;

export const timetableRowSchema = z
  .object({
    id: z.number().int().positive().nullable(),
    day_of_week: z.number().int().min(0).max(6),
    start_time: z.string().regex(TIME_RE, "required"),
    end_time: z.string().regex(TIME_RE, "required"),
    subject_id: z.number({ error: "required" }).int().positive("required"),
    staff_id: z.number().int().positive().nullable(),
    room: z.string().trim().max(50, "too_long"),
  })
  .refine((row) => row.end_time > row.start_time, {
    path: ["end_time"],
    message: "end_before_start",
  });
export type TimetableRow = z.infer<typeof timetableRowSchema>;

/** Days in display order (0 = Monday). */
export const WEEK_DAYS = [0, 1, 2, 3, 4, 5, 6] as const;

export function hhmm(time: string): string {
  return time.slice(0, 5);
}

/** Client-side overlap check mirroring the backend (same class-section, same day). */
export function findOverlaps(
  rows: readonly Pick<TimetableRow, "day_of_week" | "start_time" | "end_time">[],
): number[] {
  const bad = new Set<number>();
  rows.forEach((a, i) => {
    rows.forEach((b, j) => {
      if (j <= i || a.day_of_week !== b.day_of_week) return;
      if (a.start_time < b.end_time && b.start_time < a.end_time) {
        bad.add(i);
        bad.add(j);
      }
    });
  });
  return [...bad].sort((x, y) => x - y);
}
