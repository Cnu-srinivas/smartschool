/* Mirrors apps/backend/app/modules/attendance/schemas.py */

export type AttendanceMode = "daily" | "period";
export type AttendanceSource = "manual" | "auto_absent" | "biometric" | "leave";
export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";
export type LockReason =
  "future_date" | "holiday" | "weekly_off" | "edit_window_closed" | "outside_academic_year";

export interface ClassSectionOption {
  id: number;
  label: string;
}

export interface AttendanceSettings {
  attendance_mode: AttendanceMode;
  edit_window_days: number | null;
  weekly_off_days: number[];
  auto_absent_enabled: boolean;
}

export interface ClassSectionSetting {
  class_section_id: number;
  class_section_label: string;
  cutoff_time: string | null; // "HH:MM:SS"
  late_after: string | null;
}

export interface AttendanceType {
  id: number;
  code: string;
  name: string;
  short_code: string;
  counts_as_present: boolean;
  present_weight: string; // decimal
  is_holiday: boolean;
  is_system: boolean;
  is_active: boolean;
  sort_order: number;
}

export interface AttendanceTypeInput {
  code?: string;
  name: string;
  short_code: string;
  counts_as_present: boolean;
  present_weight: string;
  is_holiday: boolean;
  is_active: boolean;
  sort_order: number;
}

export interface Holiday {
  id: number;
  date: string;
  name: string;
  class_section_id: number | null;
  class_section_label: string | null;
}

export interface SheetRow {
  enrollment_id: number;
  student_id: number;
  admission_no: string;
  full_name: string;
  roll_no: string | null;
  attendance_id: number | null;
  attendance_type_id: number | null;
  remark: string | null;
  in_time: string | null;
  out_time: string | null;
  source: AttendanceSource | null;
  on_leave: boolean;
  leave_request_id: number | null;
}

export interface Sheet {
  class_section_id: number;
  class_section_label: string;
  date: string;
  period_id: number | null;
  subject_id: number | null;
  period_label: string | null;
  attendance_mode: AttendanceMode;
  is_holiday: boolean;
  holiday_name: string | null;
  is_weekly_off: boolean;
  can_mark: boolean;
  lock_reason: LockReason | null;
  rows: SheetRow[];
}

export interface SheetQuery {
  class_section_id: number;
  date: string;
  period_id?: number | null;
}

export interface SheetRecordInput {
  enrollment_id: number;
  attendance_type_id: number;
  remark?: string | null;
}

export interface SheetSaveInput {
  class_section_id: number;
  date: string;
  period_id?: number | null;
  subject_id?: number | null;
  period_label?: string | null;
  mark_all_type_id?: number | null;
  records: SheetRecordInput[];
}

export interface SheetSaveResult {
  created: number;
  updated: number;
  unchanged: number;
  sheet: Sheet;
}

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

export interface LeaveListParams {
  page?: number;
  size?: number;
  sort?: string;
  q?: string;
  status?: LeaveStatus;
  class_section_id?: number;
}

export interface LeaveCreateInput {
  enrollment_id: number;
  from_date: string;
  to_date: string;
  reason: string;
}

export interface Device {
  id: number;
  name: string;
  serial_number: string;
  location: string | null;
  is_active: boolean;
  last_seen_at: string | null;
  created_at: string;
}

export interface DeviceWithSecret extends Device {
  secret: string;
}

export interface DeviceInput {
  name: string;
  serial_number?: string;
  location?: string | null;
  is_active?: boolean;
}

export type PunchStatus =
  "applied" | "updated" | "ignored" | "unknown_user" | "not_enrolled" | "non_working_day";

export interface PunchLog {
  id: number;
  device_id: number;
  device_name: string;
  punch_id: string;
  user_code: string;
  punched_at: string;
  direction: "in" | "out" | "unknown";
  status: PunchStatus;
  enrollment_id: number | null;
  attendance_id: number | null;
  created_at: string;
}

export interface TypeBrief {
  id: number;
  code: string;
  name: string;
  short_code: string;
}

export interface DayInfo {
  date: string;
  is_holiday: boolean;
  is_weekly_off: boolean;
  holiday_name: string | null;
}

interface StudentCounts {
  enrollment_id: number;
  student_id: number;
  admission_no: string;
  full_name: string;
  roll_no: string | null;
  counts: Record<string, number>;
  percentage: string | null;
}

export interface RegisterRow extends StudentCounts {
  marks: (string | null)[];
  working_days: number;
  present_days: string;
}

export interface MonthlyRegister {
  class_section_id: number;
  class_section_label: string;
  year: number;
  month: number;
  days: DayInfo[];
  types: TypeBrief[];
  rows: RegisterRow[];
}

export interface SummaryRow extends StudentCounts {
  working_days: number;
  present_days: string;
}

export interface StudentSummaryReport {
  class_section_id: number;
  class_section_label: string;
  date_from: string;
  date_to: string;
  types: TypeBrief[];
  rows: SummaryRow[];
}

export interface DailySummaryRow {
  class_section_id: number;
  class_section_label: string;
  enrolled: number;
  marked: number;
  not_marked: number;
  present: number;
  absent: number;
  counts: Record<string, number>;
  percentage: string | null;
}

export interface DailySummaryReport {
  date: string;
  types: TypeBrief[];
  rows: DailySummaryRow[];
  total_enrolled: number;
  total_present: number;
  total_absent: number;
  percentage: string | null;
}

export interface PeriodSummaryRow extends StudentCounts {
  subject_id: number | null;
  subject_name: string | null;
  working_periods: number;
  present_periods: string;
}

export interface PeriodSummaryReport {
  class_section_id: number;
  class_section_label: string;
  date_from: string;
  date_to: string;
  types: TypeBrief[];
  rows: PeriodSummaryRow[];
}
