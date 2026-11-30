import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/homework/schemas.py */

export type HomeworkState = "open" | "closed";
export type StudentHomeworkState = "pending" | "submitted" | "late" | "evaluated";
export type HomeworkEvaluationStatus = "completed" | "incomplete";
export type DailyAssignmentStatus = "submitted" | "evaluated";

export interface HomeworkClassSectionRef {
  id: number;
  label: string;
}

export interface HomeworkSubjectRef {
  id: number;
  name: string;
  code: string | null;
}

export interface HomeworkStaffRef {
  id: number;
  name: string;
}

export interface HomeworkStudentRef {
  id: number;
  full_name: string;
  admission_no: string;
  roll_no: string | null;
}

/** An uploaded file referenced by a record (HomeworkFileRead / HomeworkUploadRead). */
export interface HomeworkFile {
  file_id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
}

export interface HomeworkSubjectOption {
  id: number;
  name: string;
  code: string | null;
}

export interface HomeworkStats {
  students: number;
  submitted: number;
  late: number;
  pending: number;
  evaluated: number;
}

export interface Homework {
  id: number;
  academic_year_id: number;
  class_section: HomeworkClassSectionRef;
  subject: HomeworkSubjectRef;
  subject_group_id: number | null;
  staff: HomeworkStaffRef | null;
  title: string;
  /** Sanitised HTML (server allowlist). */
  description: string;
  assign_date: string;
  due_date: string;
  max_marks: string | null;
  allow_resubmission: boolean;
  allow_late_submission: boolean;
  is_closed: boolean;
  attachments: HomeworkFile[];
  stats: HomeworkStats;
  created_at: string;
  updated_at: string;
}

/** Sortable (backend whitelist): assign_date, due_date, title, created_at, id. */
export interface HomeworkListParams extends ListParams {
  class_section_id?: number;
  subject_id?: number;
  staff_id?: number;
  state?: HomeworkState;
}

export interface HomeworkSubmission {
  id: number;
  message: string;
  submitted_at: string;
  is_late: boolean;
  revision: number;
  files: HomeworkFile[];
}

export interface HomeworkEvaluation {
  id: number;
  status: HomeworkEvaluationStatus;
  marks: string | null;
  grade: string | null;
  remarks: string | null;
  evaluated_on: string;
}

export interface HomeworkRosterRow {
  student: HomeworkStudentRef;
  enrollment_id: number;
  state: StudentHomeworkState;
  submission: HomeworkSubmission | null;
  evaluation: HomeworkEvaluation | null;
}

export interface HomeworkEvaluationItem {
  student_id: number;
  status: HomeworkEvaluationStatus;
  marks: string | null;
  grade: string | null;
  remarks: string | null;
}

export interface HomeworkEvaluationSave {
  evaluated_on: string;
  items: HomeworkEvaluationItem[];
}

export interface HomeworkEvaluationResult {
  homework_id: number;
  created: number;
  updated: number;
}

export interface DailyAssignment {
  id: number;
  academic_year_id: number;
  class_section: HomeworkClassSectionRef;
  student: HomeworkStudentRef;
  subject: HomeworkSubjectRef;
  title: string;
  description: string | null;
  assignment_date: string;
  attachment: HomeworkFile | null;
  status: DailyAssignmentStatus;
  remark: string | null;
  evaluated_by_name: string | null;
  evaluated_at: string | null;
  created_at: string;
  updated_at: string;
}

/** Sortable: assignment_date, title, status, created_at, id. */
export interface DailyAssignmentListParams extends ListParams {
  class_section_id?: number;
  subject_id?: number;
  student_id?: number;
  status?: DailyAssignmentStatus;
  date_from?: string;
  date_to?: string;
}

export interface PortalHomework {
  id: number;
  subject: HomeworkSubjectRef;
  staff_name: string | null;
  title: string;
  description: string;
  assign_date: string;
  due_date: string;
  max_marks: string | null;
  allow_resubmission: boolean;
  allow_late_submission: boolean;
  is_closed: boolean;
  can_submit: boolean;
  state: StudentHomeworkState;
  attachments: HomeworkFile[];
  submission: HomeworkSubmission | null;
  evaluation: HomeworkEvaluation | null;
}

export interface PortalHomeworkListParams extends ListParams {
  state?: HomeworkState;
  subject_id?: number;
}

export interface HomeworkReportRow {
  homework_id: number;
  title: string;
  class_section: string;
  subject: string;
  staff_name: string | null;
  assign_date: string;
  due_date: string;
  students: number;
  submitted: number;
  late: number;
  pending: number;
  evaluated: number;
  submission_rate: string;
  evaluation_rate: string;
}

export interface HomeworkEvaluationReport {
  rows: HomeworkReportRow[];
  totals: {
    homework: number;
    students: number;
    submitted: number;
    late: number;
    pending: number;
    evaluated: number;
    submission_rate: string;
  };
}

export interface HomeworkStudentReportRow {
  student_id: number;
  admission_no: string;
  full_name: string;
  roll_no: string | null;
  state: StudentHomeworkState;
  submitted_at: string | null;
  is_late: boolean;
  status: HomeworkEvaluationStatus | null;
  marks: string | null;
  grade: string | null;
  remarks: string | null;
}

export interface HomeworkStudentReport {
  homework: HomeworkReportRow;
  rows: HomeworkStudentReportRow[];
}

export interface HomeworkReportParams {
  class_section_id?: number;
  subject_id?: number;
  date_from?: string;
  date_to?: string;
}

/* ------------------------------------ Forms ------------------------------------ */

const MARKS_RE = /^\d{1,4}(\.\d{1,2})?$/;

// Messages are i18n keys of the `validation` namespace.
export const homeworkFormSchema = z
  .object({
    class_section_id: z.number({ message: "required" }).int().positive("required"),
    subject_id: z.number({ message: "required" }).int().positive("required"),
    staff_id: z.number().int().positive().nullable(),
    title: z.string().trim().min(1, "required").max(200, "too_long"),
    description: z
      .string()
      .refine((value) => value.replace(/<[^>]*>/g, "").trim().length > 0, "required"),
    assign_date: z.string().min(1, "required"),
    due_date: z.string().min(1, "required"),
    max_marks: z
      .string()
      .trim()
      .refine((value) => value === "" || (MARKS_RE.test(value) && Number(value) > 0), {
        message: "invalid_number",
      }),
    allow_resubmission: z.boolean(),
    allow_late_submission: z.boolean(),
  })
  .refine((v) => !v.assign_date || !v.due_date || v.due_date >= v.assign_date, {
    path: ["due_date"],
    message: "end_before_start",
  });
export type HomeworkFormValues = z.infer<typeof homeworkFormSchema>;

/** Form values -> API body (empty strings become null). */
export function toHomeworkBody(values: HomeworkFormValues, attachmentIds: number[]) {
  return {
    ...values,
    title: values.title.trim(),
    max_marks: values.max_marks.trim() === "" ? null : values.max_marks.trim(),
    attachment_file_ids: attachmentIds,
  };
}

export const evaluationRowSchema = z.object({
  student_id: z.number(),
  status: z.enum(["completed", "incomplete"]),
  marks: z
    .string()
    .trim()
    .refine((v) => v === "" || MARKS_RE.test(v), "invalid_number"),
  grade: z.string().trim().max(20, "too_long"),
  remarks: z.string().trim().max(2000, "too_long"),
});
export type EvaluationRowValues = z.infer<typeof evaluationRowSchema>;

/** Client check mirroring the server: 0 <= marks <= max (marks only when the homework is marked). */
export function marksError(marks: string, maxMarks: string | null): string | null {
  const value = marks.trim();
  if (value === "") return null;
  if (!MARKS_RE.test(value)) return "invalid_number";
  if (maxMarks === null) return "not_marked";
  return Number(value) > Number(maxMarks) ? "marks_above_max" : null;
}

export const dailyRemarkSchema = z.object({
  remark: z.string().trim().min(1, "required").max(2000, "too_long"),
});
export type DailyRemarkValues = z.infer<typeof dailyRemarkSchema>;

export const portalSubmissionSchema = z.object({
  message: z.string().max(5000, "too_long"),
});
export type PortalSubmissionValues = z.infer<typeof portalSubmissionSchema>;

export const portalDailySchema = z.object({
  subject_id: z.number({ message: "required" }).int().positive("required"),
  title: z.string().trim().min(1, "required").max(200, "too_long"),
  description: z.string().max(5000, "too_long"),
  assignment_date: z.string(),
});
export type PortalDailyValues = z.infer<typeof portalDailySchema>;
