import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/lesson_plan/schemas.py */

export interface LessonPlanRef {
  id: number;
  label: string;
}

export interface LessonPlanSubjectRef {
  id: number;
  name: string;
  code: string | null;
}

export interface LessonPlanStaffRef {
  id: number;
  name: string;
}

export interface LessonPlanFile {
  file_id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
}

export interface LessonPlanSubjectOption {
  id: number;
  name: string;
  code: string | null;
}

export interface LessonPlanPeriod {
  id: number;
  class_section: LessonPlanRef;
  day_of_week: number;
  start_time: string;
  end_time: string;
  subject: LessonPlanSubjectRef;
  staff: LessonPlanStaffRef | null;
  room: string | null;
}

export interface Lesson {
  id: number;
  academic_year_id: number;
  class_section: LessonPlanRef;
  subject: LessonPlanSubjectRef;
  subject_group_id: number | null;
  name: string;
  sort_order: number;
  topics_total: number;
  topics_completed: number;
  created_at: string;
  updated_at: string;
}

/** Sortable: name, sort_order, created_at, id. */
export interface LessonListParams extends ListParams {
  class_section_id?: number;
  subject_id?: number;
}

export interface Topic {
  id: number;
  lesson_id: number;
  lesson_name: string;
  class_section: LessonPlanRef;
  subject: LessonPlanSubjectRef;
  name: string;
  sort_order: number;
  is_completed: boolean;
  completed_on: string | null;
  created_at: string;
  updated_at: string;
}

/** Sortable: name, sort_order, completed_on, created_at, id. */
export interface TopicListParams extends ListParams {
  lesson_id?: number;
  class_section_id?: number;
  subject_id?: number;
  completed?: boolean;
}

export interface SyllabusTopic {
  id: number;
  name: string;
  is_completed: boolean;
  completed_on: string | null;
}

export interface SyllabusLesson {
  id: number;
  name: string;
  topics_total: number;
  topics_completed: number;
  percentage: string;
  topics: SyllabusTopic[];
}

export interface SyllabusSubject {
  subject: LessonPlanSubjectRef;
  lessons_total: number;
  topics_total: number;
  topics_completed: number;
  percentage: string;
  lessons: SyllabusLesson[];
}

export interface SyllabusStatus {
  academic_year_id: number;
  class_section: LessonPlanRef;
  subjects: SyllabusSubject[];
}

export interface LessonPlanEntry {
  id: number;
  academic_year_id: number;
  class_section: LessonPlanRef;
  subject: LessonPlanSubjectRef;
  lesson_id: number;
  lesson_name: string;
  topic_id: number;
  topic_name: string;
  topic_completed_on: string | null;
  staff: LessonPlanStaffRef | null;
  timetable_entry_id: number | null;
  plan_date: string;
  time_from: string;
  time_to: string;
  sub_topic: string | null;
  /** Rich-text fields are sanitised HTML. */
  teaching_method: string | null;
  general_objectives: string | null;
  previous_knowledge: string | null;
  comprehensive_questions: string | null;
  presentation: string | null;
  lecture_video_url: string | null;
  lecture_video_embed_url: string | null;
  attachments: LessonPlanFile[];
  comments_count: number;
  created_at: string;
  updated_at: string;
}

/** Sortable: plan_date, time_from, created_at, id. */
export interface EntryListParams extends ListParams {
  class_section_id?: number;
  subject_id?: number;
  staff_id?: number;
  lesson_id?: number;
  topic_id?: number;
  date_from?: string;
  date_to?: string;
}

export type CommentAuthor = "staff" | "student" | "parent";

export interface LessonPlanComment {
  id: number;
  entry_id: number;
  author_kind: CommentAuthor;
  author_name: string;
  message: string;
  is_mine: boolean;
  created_at: string;
}

export interface LessonCopyYear {
  id: number;
  name: string;
  start_date: string;
  end_date: string;
}

export interface LessonCopyRequest {
  source_academic_year_id: number;
  source_class_section_id: number;
  source_subject_id: number;
  target_class_section_id: number;
  target_subject_id: number;
  lesson_ids?: number[] | null;
}

export interface LessonCopyResult {
  applied: boolean;
  target_academic_year_id: number;
  lessons: {
    source_lesson_id: number;
    name: string;
    action: "create" | "merge" | "skip";
    topics: { name: string; action: "create" | "skip" }[];
  }[];
  lessons_to_create: number;
  topics_to_create: number;
}

export interface SyllabusReport {
  academic_year_id: number;
  class_section: LessonPlanRef;
  rows: {
    subject_id: number;
    subject_name: string;
    lessons: number;
    topics: number;
    completed: number;
    percentage: string;
  }[];
  detail: SyllabusSubject[];
}

export interface TeacherSyllabusRow {
  staff_id: number | null;
  staff_name: string | null;
  class_section_id: number;
  class_section: string;
  subject_id: number;
  subject_name: string;
  plans: number;
  topics_planned: number;
  topics_total: number;
  topics_completed: number;
  percentage: string;
  last_plan_date: string | null;
}

export interface TeacherSyllabusReport {
  academic_year_id: number;
  rows: TeacherSyllabusRow[];
}

export interface TeacherReportParams {
  class_section_id?: number;
  subject_id?: number;
  staff_id?: number;
  date_from?: string;
  date_to?: string;
}

export interface PortalLessonPlanEntry {
  id: number;
  subject: LessonPlanSubjectRef;
  lesson_name: string;
  topic_name: string;
  topic_completed_on: string | null;
  staff_name: string | null;
  plan_date: string;
  time_from: string;
  time_to: string;
  sub_topic: string | null;
  teaching_method: string | null;
  general_objectives: string | null;
  previous_knowledge: string | null;
  comprehensive_questions: string | null;
  presentation: string | null;
  lecture_video_url: string | null;
  lecture_video_embed_url: string | null;
  attachments: LessonPlanFile[];
  comments_count: number;
}

export interface PortalLessonPlanDetail extends PortalLessonPlanEntry {
  comments: LessonPlanComment[];
}

/* ------------------------------------ Forms ------------------------------------ */

/** One name per line (lessons / topics are created in bulk). */
export function parseNames(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

export const namesFormSchema = z.object({
  scope_id: z.number({ error: "required" }).int().positive("required"),
  subject_id: z.number().int(),
  names: z
    .string()
    .refine((v) => parseNames(v).length > 0, "required")
    .refine((v) => parseNames(v).every((n) => n.length <= 200), "too_long"),
});
export type NamesFormValues = z.infer<typeof namesFormSchema>;

export const renameFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(200, "too_long"),
  sort_order: z.number().int().min(0).nullable(),
});
export type RenameFormValues = z.infer<typeof renameFormSchema>;

const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$/;

export const entryFormSchema = z
  .object({
    class_section_id: z.number({ error: "required" }).int().positive("required"),
    subject_id: z.number({ error: "required" }).int().positive("required"),
    lesson_id: z.number({ error: "required" }).int().positive("required"),
    topic_id: z.number({ error: "required" }).int().positive("required"),
    plan_date: z.string().min(1, "required"),
    timetable_entry_id: z.number().int().nullable(),
    time_from: z.string().refine((v) => v === "" || TIME_RE.test(v), "invalid_number"),
    time_to: z.string().refine((v) => v === "" || TIME_RE.test(v), "invalid_number"),
    staff_id: z.number().int().nullable(),
    sub_topic: z.string().max(500, "too_long"),
    teaching_method: z.string(),
    general_objectives: z.string(),
    previous_knowledge: z.string(),
    comprehensive_questions: z.string(),
    presentation: z.string(),
    lecture_video_url: z.string().max(500, "too_long"),
  })
  .refine((v) => Boolean(v.timetable_entry_id) || (v.time_from !== "" && v.time_to !== ""), {
    path: ["time_from"],
    message: "required",
  })
  .refine(
    (v) => Boolean(v.timetable_entry_id) || !v.time_from || !v.time_to || v.time_from < v.time_to,
    {
      path: ["time_to"],
      message: "end_before_start",
    },
  );
export type EntryFormValues = z.infer<typeof entryFormSchema>;

export const commentSchema = z.object({
  message: z.string().trim().min(1, "required").max(2000, "too_long"),
});
export type CommentValues = z.infer<typeof commentSchema>;

/** Monday (ISO) of the week containing `iso` ("yyyy-MM-dd"). */
export function weekStart(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  const day = (d.getUTCDay() + 6) % 7;
  d.setUTCDate(d.getUTCDate() - day);
  return d.toISOString().slice(0, 10);
}

export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** 0 = Monday ... 6 = Sunday (backend convention). */
export function weekdayOf(iso: string): number {
  return (new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7;
}
