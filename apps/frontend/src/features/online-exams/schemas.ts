import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/online_exams/schemas.py (snake_case, decimals as strings). */

export const QUESTION_TYPES = [
  "single_choice",
  "multiple_choice",
  "true_false",
  "descriptive",
] as const;
export type QuestionType = (typeof QUESTION_TYPES)[number];

export const QUESTION_LEVELS = ["low", "medium", "high"] as const;
export type QuestionLevel = (typeof QUESTION_LEVELS)[number];

export const EXAM_STATUSES = ["draft", "scheduled", "open", "closed", "results_published"] as const;
export type OnlineExamStatus = (typeof EXAM_STATUSES)[number];

export type AttemptStatus = "in_progress" | "submitted";
export type StudentResultStatus =
  "not_attempted" | "in_progress" | "pending_evaluation" | "pass" | "fail";
export type PortalExamState = "upcoming" | "open" | "in_progress" | "completed" | "missed";

export const OBJECTIVE_TYPES: readonly QuestionType[] = [
  "single_choice",
  "multiple_choice",
  "true_false",
];

export interface Lookup {
  id: number;
  name: string;
}

/** OnlineExamLookups */
export interface OnlineExamLookups {
  subjects: Lookup[];
  classes: Lookup[];
}

/** OnlineExamFileRef */
export interface OnlineExamFile {
  file_id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
  url: string | null;
}

/* --------------------------------- Question bank --------------------------------- */

export interface QuestionOption {
  id: number;
  text: string;
  is_correct: boolean;
  sort_order: number;
}

/** OnlineQuestionRead */
export interface Question {
  id: number;
  subject_id: number;
  subject_name: string | null;
  class_id: number | null;
  class_name: string | null;
  question_type: QuestionType;
  level: QuestionLevel;
  /** Server-sanitised (allowlist) HTML. */
  question_html: string;
  image_file_id: number | null;
  image_url: string | null;
  explanation_html: string | null;
  word_limit: number | null;
  options: QuestionOption[];
  true_false_answer: boolean | null;
  exam_count: number;
  is_locked: boolean;
  created_at: string;
  updated_at: string;
}

/** Sortable (backend whitelist): id, created_at, updated_at, question_type, level. */
export interface QuestionListParams extends ListParams {
  subject_id?: number;
  class_id?: number;
  question_type?: QuestionType;
  level?: QuestionLevel;
  exclude_exam_id?: number;
}

export interface QuestionOptionInput {
  text: string;
  is_correct: boolean;
}

/** OnlineQuestionCreate */
export interface QuestionInput {
  subject_id: number;
  class_id: number | null;
  question_type: QuestionType;
  level: QuestionLevel;
  question_html: string;
  image_file_id: number | null;
  explanation_html: string | null;
  word_limit: number | null;
  options: QuestionOptionInput[];
  true_false_answer: boolean | null;
}

export const MAX_OPTIONS = 6;

export const questionFormSchema = z.object({
  subject_id: z.number({ message: "required" }).int().positive("required"),
  class_id: z.number().int().positive().nullable(),
  question_type: z.enum(QUESTION_TYPES),
  level: z.enum(QUESTION_LEVELS),
  question_html: z.string().trim().min(1, "required").max(20000, "too_long"),
  explanation_html: z.string().max(20000, "too_long"),
  image_file_id: z.number().int().positive().nullable(),
  word_limit: z.number().int().min(1, "invalid_number").max(5000, "invalid_number").nullable(),
  options: z
    .array(
      z.object({
        text: z.string().trim().min(1, "required").max(1000, "too_long"),
        is_correct: z.boolean(),
      }),
    )
    .max(MAX_OPTIONS),
  true_false_answer: z.boolean().nullable(),
});
export type QuestionFormValues = z.infer<typeof questionFormSchema>;

/** Problems with the answer key (shown by the options editor; keys of `onlineExams.option_errors`). */
export type OptionProblem = "need_two" | "need_one_correct" | "single_one_correct" | "duplicates";

export function optionProblems(
  type: QuestionType,
  options: readonly QuestionOptionInput[],
): OptionProblem[] {
  if (type !== "single_choice" && type !== "multiple_choice") return [];
  const problems: OptionProblem[] = [];
  const filled = options.filter((o) => o.text.trim() !== "");
  if (filled.length < 2) problems.push("need_two");
  const correct = options.filter((o) => o.is_correct).length;
  if (type === "single_choice" && correct !== 1) problems.push("single_one_correct");
  if (type === "multiple_choice" && correct < 1) problems.push("need_one_correct");
  const texts = filled.map((o) => o.text.trim().toLocaleLowerCase());
  if (new Set(texts).size !== texts.length) problems.push("duplicates");
  return problems;
}

/** Form values → API body (drops fields that do not apply to the type). */
export function toQuestionInput(values: QuestionFormValues): QuestionInput {
  const choice =
    values.question_type === "single_choice" || values.question_type === "multiple_choice";
  return {
    subject_id: values.subject_id,
    class_id: values.class_id,
    question_type: values.question_type,
    level: values.level,
    question_html: values.question_html,
    image_file_id: values.image_file_id,
    explanation_html: values.explanation_html.trim() === "" ? null : values.explanation_html,
    word_limit: values.question_type === "descriptive" ? values.word_limit : null,
    options: choice
      ? values.options.map((o) => ({ text: o.text.trim(), is_correct: o.is_correct }))
      : [],
    true_false_answer:
      values.question_type === "true_false" ? (values.true_false_answer ?? true) : null,
  };
}

export interface ImportRowError {
  row: number;
  column: string | null;
  message: string;
}

/** OnlineQuestionImportReport */
export interface QuestionImportReport {
  total_rows: number;
  valid_rows: number;
  errors: ImportRowError[];
  created: number;
  committed: boolean;
  dry_run: boolean;
}

/* ------------------------------------- Exams ------------------------------------- */

/** OnlineExamRead */
export interface OnlineExam {
  id: number;
  academic_year_id: number;
  title: string;
  instructions_html: string | null;
  starts_at: string;
  ends_at: string;
  duration_minutes: number;
  attempts_allowed: number;
  passing_percent: string;
  negative_marking: boolean;
  shuffle_questions: boolean;
  shuffle_options: boolean;
  is_published: boolean;
  results_published: boolean;
  results_published_at: string | null;
  status: OnlineExamStatus;
  question_count: number;
  total_marks: string;
  student_count: number;
  attempt_count: number;
  created_at: string;
  updated_at: string;
}

/** Sortable (backend whitelist): title, starts_at, ends_at, created_at. */
export interface ExamListParams extends ListParams {
  status?: OnlineExamStatus;
}

/** OnlineExamCreate */
export interface ExamInput {
  title: string;
  instructions_html: string | null;
  starts_at: string;
  ends_at: string;
  duration_minutes: number;
  attempts_allowed: number;
  passing_percent: string;
  negative_marking: boolean;
  shuffle_questions: boolean;
  shuffle_options: boolean;
}

const PERCENT_RE = /^\d{1,3}(\.\d{1,2})?$/;

export const examFormSchema = z
  .object({
    title: z.string().trim().min(1, "required").max(200, "too_long"),
    instructions_html: z.string().max(20000, "too_long"),
    /** `datetime-local` values ("2026-05-01T09:00"), browser time zone. */
    starts_at: z.string().min(1, "required"),
    ends_at: z.string().min(1, "required"),
    duration_minutes: z.number({ message: "required" }).int().min(1, "invalid_number").max(1440),
    attempts_allowed: z.number({ message: "required" }).int().min(1, "invalid_number").max(20),
    passing_percent: z
      .string()
      .trim()
      .regex(PERCENT_RE, "invalid_number")
      .refine((v) => Number(v) <= 100, "percent_max"),
    negative_marking: z.boolean(),
    shuffle_questions: z.boolean(),
    shuffle_options: z.boolean(),
  })
  .refine((v) => !v.starts_at || !v.ends_at || new Date(v.ends_at) > new Date(v.starts_at), {
    path: ["ends_at"],
    message: "end_before_start",
  });
export type ExamFormValues = z.infer<typeof examFormSchema>;

/** ISO → value for `<input type="datetime-local">` (browser time zone). */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** `datetime-local` value → ISO with offset (UTC). */
export function fromLocalInput(local: string): string {
  return new Date(local).toISOString();
}

/** Minutes between the two local values (NaN when incomplete). */
export function windowMinutes(startsAt: string, endsAt: string): number {
  return (new Date(endsAt).getTime() - new Date(startsAt).getTime()) / 60_000;
}

export function toExamInput(values: ExamFormValues): ExamInput {
  return {
    title: values.title.trim(),
    instructions_html: values.instructions_html.trim() === "" ? null : values.instructions_html,
    starts_at: fromLocalInput(values.starts_at),
    ends_at: fromLocalInput(values.ends_at),
    duration_minutes: values.duration_minutes,
    attempts_allowed: values.attempts_allowed,
    passing_percent: values.passing_percent,
    negative_marking: values.negative_marking,
    shuffle_questions: values.shuffle_questions,
    shuffle_options: values.shuffle_options,
  };
}

export interface QuestionBrief {
  id: number;
  question_type: QuestionType;
  level: QuestionLevel;
  question_html: string;
  subject_name: string | null;
}

/** OnlineExamItemRead */
export interface ExamItem {
  id: number;
  question_id: number;
  marks: string;
  negative_marks: string;
  sort_order: number;
  question: QuestionBrief;
}

export interface ExamItemsAdd {
  question_ids: number[];
  marks: string;
  negative_marks: string;
}

export interface ExamItemUpdate {
  marks?: string;
  negative_marks?: string;
  sort_order?: number;
}

/** OnlineExamStudentRead */
export interface ExamStudent {
  id: number;
  enrollment_id: number;
  student_id: number;
  student_name: string;
  admission_no: string;
  class_section_id: number;
  class_section_label: string;
  roll_no: string | null;
  attempts_used: number;
  status: StudentResultStatus;
  best_score: string | null;
  best_percentage: string | null;
}

export interface AssignResult {
  added: number;
  already_assigned: number;
}

/* ------------------------------- Attempts & results ------------------------------ */

/** OnlineAttemptRead */
export interface Attempt {
  id: number;
  exam_id: number;
  exam_title: string;
  attempt_no: number;
  exam_student_id: number;
  student_id: number;
  student_name: string;
  admission_no: string;
  class_section_label: string;
  status: AttemptStatus;
  started_at: string;
  deadline_at: string;
  submitted_at: string | null;
  auto_submitted: boolean;
  score: string | null;
  max_score: string | null;
  percentage: string | null;
  pending_evaluation: boolean;
}

export interface ReviewOption {
  id: number;
  text: string;
  is_correct: boolean;
  selected: boolean;
}

/** OnlineReviewItem */
export interface ReviewItem {
  item_id: number;
  answer_id: number | null;
  position: number;
  question_type: QuestionType;
  question_html: string;
  image_url: string | null;
  explanation_html: string | null;
  marks: string;
  negative_marks: string;
  word_limit: number | null;
  options: ReviewOption[];
  answered: boolean;
  answer_text: string | null;
  attachment: OnlineExamFile | null;
  marks_awarded: string | null;
  is_correct: boolean | null;
  remark: string | null;
  evaluated_at: string | null;
  needs_evaluation: boolean;
}

export interface AttemptDetail extends Attempt {
  items: ReviewItem[];
}

export interface EvaluationInput {
  marks: string;
  remark: string | null;
}

/** OnlineResultRow */
export interface ResultRow {
  exam_student_id: number;
  student_id: number;
  student_name: string;
  admission_no: string;
  class_section_id: number;
  class_section_label: string;
  roll_no: string | null;
  attempts_used: number;
  attempt_id: number | null;
  status: StudentResultStatus;
  score: string | null;
  max_score: string;
  percentage: string | null;
  rank: number | null;
}

export interface ResultSummary {
  assigned: number;
  attempted: number;
  passed: number;
  failed: number;
  pending_evaluation: number;
  in_progress: number;
  average_percentage: string | null;
  highest_score: string | null;
}

/** OnlineExamResults */
export interface ExamResults {
  exam: OnlineExam;
  summary: ResultSummary;
  rows: ResultRow[];
}

export interface ExamsReportRow {
  exam_id: number;
  title: string;
  starts_at: string;
  ends_at: string;
  status: OnlineExamStatus;
  question_count: number;
  total_marks: string;
  assigned: number;
  attempted: number;
  passed: number;
  failed: number;
  pending_evaluation: number;
  average_percentage: string | null;
}

export interface ExamsReport {
  rows: ExamsReportRow[];
}

export interface AttemptsReport {
  rows: Attempt[];
  truncated: boolean;
}

/* ------------------------------------- Portal ------------------------------------ */

export interface PortalResultBrief {
  score: string | null;
  max_score: string;
  percentage: string | null;
  passed: boolean | null;
  rank: number | null;
  status: StudentResultStatus;
}

/** PortalOnlineExam */
export interface PortalExam {
  id: number;
  title: string;
  starts_at: string;
  ends_at: string;
  duration_minutes: number;
  attempts_allowed: number;
  attempts_used: number;
  question_count: number;
  total_marks: string;
  passing_percent: string;
  negative_marking: boolean;
  state: PortalExamState;
  can_start: boolean;
  active_attempt_id: number | null;
  results_published: boolean;
  result: PortalResultBrief | null;
}

export interface PortalAttemptBrief {
  id: number;
  attempt_no: number;
  status: AttemptStatus;
  started_at: string;
  deadline_at: string;
  submitted_at: string | null;
  auto_submitted: boolean;
}

export interface PortalExamDetail extends PortalExam {
  instructions_html: string | null;
  attempts: PortalAttemptBrief[];
}

export interface PaperOption {
  id: number;
  text: string;
}

export interface SavedAnswer {
  selected_option_ids: number[];
  answer_text: string | null;
  attachment: OnlineExamFile | null;
  saved_at: string;
}

/** PortalOnlinePaperQuestion: never carries the correct answers. */
export interface PaperQuestion {
  item_id: number;
  position: number;
  question_type: QuestionType;
  question_html: string;
  image_url: string | null;
  marks: string;
  negative_marks: string;
  word_limit: number | null;
  options: PaperOption[];
  answer: SavedAnswer | null;
}

/** PortalOnlineAttemptPaper */
export interface AttemptPaper {
  attempt_id: number;
  exam_id: number;
  exam_title: string;
  attempt_no: number;
  status: AttemptStatus;
  started_at: string;
  deadline_at: string;
  server_now: string;
  remaining_seconds: number;
  negative_marking: boolean;
  questions: PaperQuestion[];
}

/** PortalOnlineAnswerSave */
export interface AnswerSave {
  selected_option_ids: number[];
  answer_text: string | null;
  attachment_file_id: number | null;
}

export interface AnswerSaved {
  item_id: number;
  answer: SavedAnswer;
  remaining_seconds: number;
}

export interface AttemptSubmitted {
  attempt_id: number;
  status: AttemptStatus;
  submitted_at: string | null;
  auto_submitted: boolean;
  answered_count: number;
  question_count: number;
}

/** PortalOnlineExamResult */
export interface PortalExamResult {
  exam_id: number;
  title: string;
  passing_percent: string;
  attempt_id: number | null;
  result: PortalResultBrief;
  items: ReviewItem[];
}
