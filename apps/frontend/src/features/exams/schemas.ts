/* Mirrors apps/backend/app/modules/exams/schemas.py */

export type ExamType = "marks" | "grade_only" | "gpa" | "average";
export type RankMethod = "competition" | "dense";
export type AbsentPolicy = "fail" | "exclude";
export type MarkStatus = "present" | "absent" | "exempt";
export type TemplateKind = "admit_card" | "marksheet";
export type ResultStatus = "pass" | "fail" | "incomplete";

export const EXAM_TYPES: readonly ExamType[] = ["marks", "grade_only", "gpa", "average"];

export interface Option {
  id: number;
  label: string;
}

export interface Band {
  id?: number;
  min_percent: string;
  max_percent: string;
  grade: string;
  grade_point: string | null;
  remark: string | null;
}

export interface GradingScale {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  bands: Band[];
  in_use: boolean;
}

export interface GradingScaleInput {
  name: string;
  description: string | null;
  is_active: boolean;
  bands: Band[];
}

export interface Division {
  id: number;
  name: string;
  min_percent: string;
  max_percent: string;
}

export interface DivisionInput {
  name: string;
  min_percent: string;
  max_percent: string;
}

export interface ExamGroup {
  id: number;
  name: string;
  exam_type: ExamType;
  grading_scale_id: number | null;
  grading_scale_name: string | null;
  rank_method: RankMethod;
  absent_policy: AbsentPolicy;
  consolidated_pass_percent: string | null;
  description: string | null;
  is_active: boolean;
  exam_count: number;
}

export interface ExamGroupInput {
  name: string;
  exam_type: ExamType;
  grading_scale_id: number | null;
  rank_method: RankMethod;
  absent_policy: AbsentPolicy;
  consolidated_pass_percent: string | null;
  description: string | null;
  is_active: boolean;
}

export interface Exam {
  id: number;
  exam_group_id: number;
  exam_group_name: string | null;
  exam_type: ExamType | null;
  academic_year_id: number;
  name: string;
  description: string | null;
  overall_pass_percent: string | null;
  use_exam_roll_no: boolean;
  is_published: boolean;
  published_at: string | null;
  ranks_generated_at: string | null;
  is_active: boolean;
  subject_count: number;
  student_count: number;
}

export interface ExamInput {
  exam_group_id?: number;
  name: string;
  description: string | null;
  overall_pass_percent: string | null;
  use_exam_roll_no: boolean;
  is_active: boolean;
}

export interface ExamListParams {
  page?: number;
  size?: number;
  sort?: string;
  q?: string;
  exam_group_id?: number;
  is_published?: boolean;
}

export interface Link {
  exam_id: number;
  exam_name: string;
  weightage: string;
}

export interface ExamSubject {
  id: number;
  exam_id: number;
  class_section_id: number;
  class_section_label: string | null;
  subject_id: number;
  subject_name: string | null;
  subject_code: string | null;
  exam_date: string | null;
  start_time: string | null;
  duration_minutes: number | null;
  room: string | null;
  max_marks: string;
  pass_marks: string;
  credit_hours: string;
  sort_order: number;
  marks_entered: number;
}

export interface ExamSubjectInput {
  class_section_id?: number;
  subject_id?: number;
  exam_date: string | null;
  start_time: string | null;
  duration_minutes: number | null;
  room: string | null;
  max_marks: string;
  pass_marks: string;
  credit_hours: string;
  sort_order?: number;
}

export interface ScheduleRow extends ExamSubject {
  exam_name: string;
  exam_group_name: string;
}

export interface ExamStudent {
  id: number;
  exam_id: number;
  enrollment_id: number;
  student_id: number;
  admission_no: string;
  full_name: string;
  class_section_id: number;
  class_section_label: string;
  roll_no: string | null;
  exam_roll_no: string | null;
  teacher_remark: string | null;
  rank: number | null;
}

export interface MarkRow {
  exam_student_id: number;
  enrollment_id: number;
  student_id: number;
  admission_no: string;
  full_name: string;
  roll_no: string | null;
  status: MarkStatus | null;
  marks: string | null;
  note: string | null;
}

export interface MarksGrid {
  exam_id: number;
  exam_subject: ExamSubject;
  locked: boolean;
  rows: MarkRow[];
}

export interface MarkInput {
  exam_student_id: number;
  status: MarkStatus;
  marks: string | null;
  note: string | null;
}

export interface MarksSaveResult {
  saved: number;
  grid: MarksGrid;
}

export interface ImportResult {
  dry_run: boolean;
  saved: number;
  rows: {
    line: number;
    admission_no: string;
    exam_student_id: number | null;
    status: MarkStatus | null;
    marks: string | null;
    note: string | null;
  }[];
  errors: { line: number; message: string }[];
}

export interface SubjectResult {
  exam_subject_id: number;
  subject_id: number;
  name: string;
  status: MarkStatus | "missing";
  marks: string | null;
  max_marks: string;
  pass_marks: string;
  credit_hours: string;
  counted: boolean;
  percentage: string | null;
  grade: string | null;
  grade_point: string | null;
  passed: boolean | null;
}

export interface ResultRow {
  exam_student_id: number;
  enrollment_id: number;
  student_id: number;
  admission_no: string;
  full_name: string;
  roll_no: string | null;
  subjects: SubjectResult[];
  total_obtained: string;
  total_max: string;
  percentage: string | null;
  grade: string | null;
  grade_point: string | null;
  gpa: string | null;
  division: string | null;
  status: ResultStatus;
  rank: number | null;
  stored_rank: number | null;
  teacher_remark: string | null;
}

export interface ExamResults {
  exam: Exam;
  class_section_id: number;
  class_section_label: string;
  exam_type: ExamType;
  rank_method: RankMethod;
  subjects: {
    exam_subject_id: number;
    subject_id: number;
    name: string;
    max_marks: string;
    pass_marks: string;
    credit_hours: string;
  }[];
  rows: ResultRow[];
  passed: number;
  failed: number;
  incomplete: number;
}

export interface ConsolidatedRow {
  enrollment_id: number;
  student_id: number;
  admission_no: string;
  full_name: string;
  roll_no: string | null;
  components: {
    exam_id: number;
    percentage: string | null;
    gpa: string | null;
    status: ResultStatus | null;
  }[];
  subjects: { subject_id: number; name: string; percentage: string | null; grade: string | null }[];
  percentage: string | null;
  gpa: string | null;
  grade: string | null;
  division: string | null;
  status: ResultStatus;
  rank: number | null;
}

export interface ConsolidatedResults {
  exam_group_id: number;
  class_section_id: number;
  class_section_label: string;
  exam_type: ExamType;
  links: Link[];
  rows: ConsolidatedRow[];
}

export interface RankReport {
  exam_id: number;
  class_section_id: number;
  ranks_generated_at: string | null;
  rows: {
    exam_student_id: number;
    admission_no: string;
    full_name: string;
    roll_no: string | null;
    rank: number | null;
    percentage: string | null;
    gpa: string | null;
    status: ResultStatus;
  }[];
}

export interface PrintTemplate {
  id: number;
  kind: TemplateKind;
  name: string;
  heading: string | null;
  subheading: string | null;
  footer_text: string | null;
  signature_left: string | null;
  signature_middle: string | null;
  signature_right: string | null;
  show_logo: boolean;
  show_rank: boolean;
  show_grade: boolean;
  show_division: boolean;
  show_teacher_remark: boolean;
  is_default: boolean;
}

export type PrintTemplateInput = Omit<PrintTemplate, "id">;
