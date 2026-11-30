/**
 * Types for the student / parent portal. They mirror the backend Pydantic schemas of the
 * endpoints the portal calls (snake_case, money and decimals as strings):
 * - apps/backend/app/modules/portal/schemas.py        (summary, profile, timetable, admit cards)
 * - apps/backend/app/modules/attendance/schemas.py    (PortalAttendanceMonth, LeaveRead)
 * - apps/backend/app/modules/exams/schemas.py         (PortalExamSummary, PortalExamResult, ScheduleRow)
 * - apps/backend/app/modules/fees/schemas.py          (StudentFeeAccount, PaymentRead, OfflineSubmissionRead)
 * - apps/backend/app/modules/payments/schemas.py      (PortalGateway, CheckoutRead)
 * - apps/backend/app/modules/communications/schemas.py (NoticeRead, NotificationRead)
 */
import { z } from "zod";

/* ------------------------------------ Summary ----------------------------------- */

export interface PortalYear {
  id: number;
  name: string;
}

export interface PortalStudentBrief {
  id: number;
  full_name: string;
  admission_no: string;
  class_section_label: string | null;
  roll_no: string | null;
  photo_url: string | null;
}

export interface DashboardAttendance {
  working_days: number;
  present_days: string;
  percentage: string | null;
  today_status: string | null;
}

export interface DashboardFees {
  currency: string;
  total_balance: string;
  total_accrued_fine: string;
  overdue_amount: string;
  next_due_date: string | null;
  next_due_amount: string | null;
}

export interface DashboardExam {
  exam_id: number;
  exam_name: string;
  subject_name: string | null;
  exam_date: string;
  start_time: string | null;
  room: string | null;
}

export interface DashboardResult {
  exam_id: number;
  exam_name: string;
  percentage: string | null;
  grade: string | null;
  status: string;
  published_at: string | null;
}

export interface DashboardNotice {
  id: number;
  title: string;
  publish_date: string;
  is_read: boolean | null;
}

/** A section is `null` when its module or portal feature is switched off. */
export interface PortalSummary {
  student: PortalStudentBrief;
  academic_year: PortalYear | null;
  today: string;
  attendance: DashboardAttendance | null;
  fees: DashboardFees | null;
  upcoming_exams: DashboardExam[] | null;
  latest_result: DashboardResult | null;
  latest_notices: DashboardNotice[] | null;
  pending_leave_requests: number | null;
  unread_notifications: number;
}

/* ------------------------------------ Profile ----------------------------------- */

export interface ProfileGuardian {
  father_name: string | null;
  father_phone: string | null;
  father_occupation: string | null;
  mother_name: string | null;
  mother_phone: string | null;
  mother_occupation: string | null;
  guardian_is: string;
  guardian_name: string | null;
  guardian_relation: string | null;
  guardian_phone: string | null;
  guardian_email: string | null;
  guardian_address: string | null;
}

export interface ProfileDocument {
  id: number;
  title: string;
  file_name: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
}

export interface ProfileTimelineEntry {
  id: number;
  title: string;
  entry_date: string;
  description: string | null;
  has_file: boolean;
}

export interface PortalProfile {
  id: number;
  admission_no: string;
  admission_date: string | null;
  full_name: string;
  first_name: string;
  middle_name: string | null;
  last_name: string | null;
  gender: string | null;
  date_of_birth: string | null;
  blood_group: string | null;
  religion: string | null;
  category_name: string | null;
  house_name: string | null;
  mobile_no: string | null;
  email: string | null;
  current_address: string | null;
  permanent_address: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  photo_url: string | null;
  enrollment: {
    academic_year: PortalYear;
    class_section_label: string;
    roll_no: string | null;
    status: string;
  } | null;
  guardians: ProfileGuardian[];
  documents: ProfileDocument[];
  timeline: ProfileTimelineEntry[] | null;
  can_edit: boolean;
}

/* ----------------------------------- Timetable ---------------------------------- */

export interface PortalTimetableEntry {
  id: number;
  /** 0 = Monday … 6 = Sunday */
  day_of_week: number;
  start_time: string;
  end_time: string;
  subject_name: string;
  subject_code: string | null;
  teacher_name: string | null;
  room: string | null;
}

export interface PortalTimetable {
  academic_year_id: number;
  class_section_label: string | null;
  week_start_day: number;
  entries: PortalTimetableEntry[];
}

/* ----------------------------------- Attendance --------------------------------- */

export interface AttendanceDay {
  date: string;
  is_holiday: boolean;
  is_weekly_off: boolean;
  holiday_name: string | null;
}

export interface AttendanceTypeBrief {
  id: number;
  code: string;
  name: string;
  short_code: string;
}

export interface PortalAttendanceMonth {
  student_id: number;
  year: number;
  month: number;
  days: AttendanceDay[];
  /** Aligned with `days`: the type short code, or null when not marked. */
  marks: (string | null)[];
  types: AttendanceTypeBrief[];
  /** Keyed by type `code`. */
  counts: Record<string, number>;
  working_days: number;
  present_days: string;
  percentage: string | null;
}

export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";

export interface LeaveRequest {
  id: number;
  enrollment_id: number;
  student_id: number;
  student_name: string;
  admission_no: string;
  class_section_id: number;
  class_section_label: string;
  from_date: string;
  to_date: string;
  days: number;
  reason: string;
  document_file_id: number | null;
  status: LeaveStatus;
  applied_by_user_id: number | null;
  reviewed_by_user_id: number | null;
  reviewed_at: string | null;
  review_note: string | null;
  created_at: string;
}

export interface PortalUpload {
  id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
}

// Messages are i18n keys of the `validation` namespace.
export const leaveFormSchema = z
  .object({
    from_date: z.string().min(1, "required"),
    to_date: z.string().min(1, "required"),
    reason: z.string().trim().min(1, "required").max(2000, "too_long"),
    document_file_id: z.number().nullable(),
  })
  .refine((v) => !v.from_date || !v.to_date || v.from_date <= v.to_date, {
    path: ["to_date"],
    message: "end_before_start",
  });
export type LeaveFormValues = z.infer<typeof leaveFormSchema>;

/* ------------------------------------- Exams ------------------------------------ */

export type ExamType = "marks" | "grade_only" | "gpa" | "average";

export interface PortalExamSummary {
  exam_id: number;
  exam_name: string;
  exam_group_name: string;
  exam_type: ExamType;
  published_at: string | null;
  percentage: string | null;
  grade: string | null;
  gpa: string | null;
  status: string;
  rank: number | null;
}

export interface SubjectResult {
  exam_subject_id: number;
  subject_id: number;
  name: string;
  status: string;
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

export interface PortalExamResult {
  exam: PortalExamSummary;
  subjects: SubjectResult[];
  total_obtained: string;
  total_max: string;
  division: string | null;
  teacher_remark: string | null;
}

export interface ExamScheduleRow {
  id: number;
  exam_id: number;
  exam_name: string;
  exam_group_name: string;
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
}

export interface PortalAdmitCard {
  exam_id: number;
  exam_name: string;
  exam_group_name: string;
  first_date: string | null;
  last_date: string | null;
  papers: number;
}

/* ------------------------------------- Fees ------------------------------------- */

export type LineKind = "fee" | "fine" | "opening_balance";

export interface InvoiceLine {
  id: number;
  invoice_id: number;
  kind: LineKind;
  fee_type_id: number | null;
  parent_line_id: number | null;
  description: string;
  amount: string;
  discount_amount: string;
  paid_amount: string;
  carried_forward_amount: string;
  balance: string;
  due_date: string;
  accrued_fine: string;
  is_overdue: boolean;
}

export interface Invoice {
  id: number;
  invoice_no: string;
  student_id: number;
  academic_year_id: number;
  kind: string;
  status: "active" | "cancelled";
  title: string;
  total_amount: string;
  total_discount: string;
  total_paid: string;
  total_balance: string;
  total_accrued_fine: string;
  lines: InvoiceLine[];
  created_at: string;
}

export interface StudentFeeAccount {
  student_id: number;
  admission_no: string;
  full_name: string;
  class_section_label: string | null;
  enrollment_id: number | null;
  as_of: string;
  total_balance: string;
  total_accrued_fine: string;
  invoices: Invoice[];
}

export interface PaymentAllocation {
  id: number;
  invoice_line_id: number;
  amount: string;
  description: string;
}

export interface FeePayment {
  id: number;
  receipt_no: string;
  student_id: number;
  amount: string;
  currency: string;
  method: string;
  source: "counter" | "online" | "offline";
  status: "completed" | "reversed";
  reference: string | null;
  paid_at: string;
  provider: string | null;
  allocations: PaymentAllocation[];
  created_at: string;
}

export interface OfflineSubmission {
  id: number;
  student_id: number;
  amount: string;
  requested_lines: { line_id: number; amount: string }[];
  paid_on: string;
  bank_from: string | null;
  bank_account_to: string | null;
  reference: string;
  note: string | null;
  slip_file_id: number;
  status: "pending" | "approved" | "rejected";
  reviewed_at: string | null;
  review_note: string | null;
  payment_id: number | null;
  receipt_no: string | null;
  created_at: string;
}

export type GatewayProvider = "stripe" | "razorpay" | "paypal";
export type IntentStatus = "created" | "pending" | "succeeded" | "failed" | "expired";

export interface PortalGateway {
  provider: GatewayProvider;
  display_name: string;
}

export interface CheckoutStart {
  student_id: number;
  provider: GatewayProvider;
  line_ids: number[];
  include_fines: boolean;
  idempotency_key: string;
}

export interface Checkout {
  public_ref: string;
  provider: GatewayProvider;
  status: IntentStatus;
  amount: string;
  currency: string;
  redirect_url: string | null;
  client_params: Record<string, unknown>;
  lines: { invoice_line_id: number; amount: string; fine_amount: string }[];
  fee_payment_id: number | null;
  receipt_no: string | null;
  failure_reason: string | null;
}

/** Provider return parameters: forwarded to the server, which verifies them (never trusted). */
export interface CheckoutVerify {
  session_id?: string;
  razorpay_order_id?: string;
  razorpay_payment_id?: string;
  razorpay_signature?: string;
  token?: string;
  order_id?: string;
}

export const offlinePaymentSchema = z.object({
  paid_on: z.string().min(1, "required"),
  reference: z.string().trim().min(1, "required").max(100, "too_long"),
  bank_from: z.string().trim().max(150, "too_long"),
  bank_account_to: z.string().trim().max(150, "too_long"),
  note: z.string().trim().max(1000, "too_long"),
});
export type OfflinePaymentValues = z.infer<typeof offlinePaymentSchema>;

/* -------------------------------- Notices & inbox -------------------------------- */

export interface NoticeAttachment {
  file_id: number;
  name: string;
  content_type: string;
  size_bytes: number;
  url: string;
}

export interface Notice {
  id: number;
  title: string;
  body_html: string;
  publish_date: string;
  expiry_date: string | null;
  attachments: NoticeAttachment[];
  created_by_name: string | null;
  is_read: boolean | null;
  created_at: string;
}

export interface PortalNotification {
  id: number;
  title: string;
  body: string | null;
  link: string | null;
  event_key: string | null;
  read_at: string | null;
  created_at: string;
}
