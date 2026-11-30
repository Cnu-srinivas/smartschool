import type { PermissionKey } from "@/config/resources";
import type { AdmissionListItem } from "@/features/admissions/schemas";
import type { Page } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/student_reports/schemas.py. Passwords are never returned. */

export interface ReportColumn {
  key: string;
  label: string;
  field_type: string;
}

export interface StudentReportRow {
  student_id: number;
  admission_no: string;
  full_name: string;
  admission_date: string | null;
  class_section_id: number | null;
  class_section_label: string | null;
  roll_no: string | null;
  gender: string | null;
  date_of_birth: string | null;
  category: string | null;
  house: string | null;
  mobile_no: string | null;
  email: string | null;
  guardian_name: string | null;
  guardian_phone: string | null;
  is_rte: boolean;
  is_active: boolean;
  custom_fields: Record<string, unknown>;
}

export interface StudentReportPage extends Page<StudentReportRow> {
  custom_columns: ReportColumn[];
}

export interface GuardianReportRow {
  student_id: number;
  admission_no: string;
  full_name: string;
  class_section_label: string | null;
  roll_no: string | null;
  mobile_no: string | null;
  guardian_id: number | null;
  guardian_is: string | null;
  guardian_name: string | null;
  guardian_relation: string | null;
  guardian_phone: string | null;
  guardian_email: string | null;
  guardian_occupation: string | null;
  father_name: string | null;
  father_phone: string | null;
  mother_name: string | null;
  mother_phone: string | null;
}

export interface HistoryEnrollment {
  academic_year_id: number;
  academic_year_name: string;
  class_section_label: string;
  roll_no: string | null;
  status: string;
  enrolled_on: string | null;
  left_on: string | null;
}

export interface HistoryRow {
  student_id: number;
  admission_no: string;
  full_name: string;
  admission_date: string | null;
  is_active: boolean;
  current_class_section_label: string | null;
  enrollments: HistoryEnrollment[];
}

export interface LoginInfo {
  username: string;
  is_active: boolean;
  last_login_at: string | null;
  must_change_password: boolean;
}

export interface LoginReportRow {
  student_id: number;
  admission_no: string;
  full_name: string;
  class_section_label: string | null;
  roll_no: string | null;
  student_login: LoginInfo | null;
  parent_login: LoginInfo | null;
}

export interface ClassSubjectRow {
  class_section_id: number;
  class_section_label: string;
  subject_id: number;
  subject_name: string;
  subject_code: string | null;
  subject_type: string;
  teachers: string[];
  periods_per_week: number;
}

export interface SiblingRow {
  guardian_id: number;
  guardian_name: string;
  guardian_phone: string | null;
  father_name: string | null;
  mother_name: string | null;
  child_count: number;
  children: {
    student_id: number;
    admission_no: string;
    full_name: string;
    class_section_label: string | null;
    is_active: boolean;
  }[];
}

export interface ProfileRow {
  student_id: number;
  admission_no: string;
  full_name: string;
  photo_url: string | null;
  class_section_label: string | null;
  roll_no: string | null;
  values: Record<string, unknown>;
}

export interface ProfilePage extends Page<ProfileRow> {
  fields: string[];
  custom_columns: ReportColumn[];
}

export interface GenderRatioRow {
  class_section_id: number;
  class_section_label: string;
  male: number;
  female: number;
  other: number;
  unspecified: number;
  total: number;
  boys_to_girls: string | null;
}

export interface GenderRatioReport {
  academic_year_id: number;
  rows: GenderRatioRow[];
  totals: GenderRatioRow;
}

export interface TeacherRatioRow {
  class_section_id: number;
  class_section_label: string;
  students: number;
  teachers: number;
  students_per_teacher: string | null;
  ratio: string | null;
}

export interface TeacherRatioReport {
  academic_year_id: number;
  rows: TeacherRatioRow[];
  totals: TeacherRatioRow;
}

export interface OnlineAdmissionPage extends Page<AdmissionListItem> {
  status_counts: Record<string, number>;
}

export type StudentReportKey =
  | "students"
  | "guardians"
  | "history"
  | "login-credentials"
  | "class-subjects"
  | "admissions"
  | "siblings"
  | "profiles"
  | "gender-ratio"
  | "teacher-ratio"
  | "online-admissions";

export const STUDENT_REPORTS: readonly { key: StudentReportKey; perm: PermissionKey }[] = [
  { key: "students", perm: "student_report:view" },
  { key: "guardians", perm: "guardian_report:view" },
  { key: "history", perm: "student_history:view" },
  { key: "login-credentials", perm: "student_login_credential_report:view" },
  { key: "class-subjects", perm: "class_subject_report:view" },
  { key: "admissions", perm: "admission_report:view" },
  { key: "siblings", perm: "sibling_report:view" },
  { key: "profiles", perm: "student_profile:view" },
  { key: "gender-ratio", perm: "student_gender_ratio_report:view" },
  { key: "teacher-ratio", perm: "student_teacher_ratio_report:view" },
  { key: "online-admissions", perm: "online_admission_report:view" },
];

export const ALL_STUDENT_REPORT_PERMS: PermissionKey[] = STUDENT_REPORTS.map((r) => r.perm);

/** Filter state shared by the student-list reports (sent as query params). */
export interface StudentReportFilters {
  class_section_id?: number;
  gender?: string;
  status?: "active" | "disabled" | "all";
  is_rte?: boolean;
  category_id?: number;
  date_from?: string;
  date_to?: string;
  admission_year?: number;
}
