import { z } from "zod";

import { moneySchema, optionalMoneySchema } from "@/components/form";
import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/hr/schemas.py (snake_case, money = decimal string). */

export type Gender = "male" | "female" | "other";
export type MaritalStatus = "single" | "married" | "widowed" | "separated" | "not_specified";
export type ContractType = "permanent" | "probation" | "contract" | "temporary" | "other";
export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";
export type PayslipStatus = "draft" | "finalized" | "paid";
export type PaymentMethod = "cash" | "cheque" | "bank_transfer" | "online";
export type ComponentKind = "earning" | "deduction";
export type CalcType = "fixed" | "percent_of_basic";
export type AttendanceCategory = "present" | "late" | "absent" | "half_day" | "holiday" | "leave";

export const GENDERS: readonly Gender[] = ["male", "female", "other"];
export const MARITAL_STATUSES: readonly MaritalStatus[] = [
  "single",
  "married",
  "widowed",
  "separated",
  "not_specified",
];
export const CONTRACT_TYPES: readonly ContractType[] = [
  "permanent",
  "probation",
  "contract",
  "temporary",
  "other",
];
export const PAYMENT_METHODS: readonly PaymentMethod[] = [
  "cash",
  "cheque",
  "bank_transfer",
  "online",
];
export const ATTENDANCE_CATEGORIES: readonly AttendanceCategory[] = [
  "present",
  "late",
  "absent",
  "half_day",
  "holiday",
  "leave",
];

export interface Master {
  id: number;
  name: string;
  is_active: boolean;
  staff_count: number;
}
export interface MasterRef {
  id: number;
  name: string;
  is_active: boolean;
}
export interface RoleRef {
  id: number;
  name: string;
  is_superadmin: boolean;
}

/** Sortable: employee_id, first_name, full_name, date_of_joining, created_at, id. */
export interface StaffListParams extends ListParams {
  department_id?: number;
  designation_id?: number;
  role_id?: number;
  contract_type?: ContractType;
}

export interface StaffListItem {
  id: number;
  employee_id: string;
  first_name: string;
  last_name: string | null;
  full_name: string;
  email: string | null;
  phone: string | null;
  gender: Gender | null;
  department: MasterRef | null;
  designation: MasterRef | null;
  date_of_joining: string | null;
  contract_type: ContractType | null;
  photo_file_id: number | null;
  is_active: boolean;
  role: RoleRef | null;
  user_id: number | null;
}

export interface DisabledStaffItem extends StaffListItem {
  disabled_on: string | null;
  disable_reason: string | null;
}

export interface StaffAccount {
  user_id: number;
  username: string;
  email: string | null;
  is_active: boolean;
  role: RoleRef | null;
  last_login_at: string | null;
}

export interface Staff extends StaffListItem {
  father_name: string | null;
  mother_name: string | null;
  date_of_birth: string | null;
  marital_status: MaritalStatus | null;
  emergency_phone: string | null;
  current_address: string | null;
  permanent_address: string | null;
  department_id: number | null;
  designation_id: number | null;
  qualification: string | null;
  work_experience: string | null;
  date_of_leaving: string | null;
  work_shift: string | null;
  work_location: string | null;
  basic_salary: string;
  epf_no: string | null;
  bank_account_name: string | null;
  bank_account_no: string | null;
  bank_name: string | null;
  bank_branch: string | null;
  bank_ifsc: string | null;
  social_links: Record<string, string>;
  note: string | null;
  /** Custom-field values (multiselect values are string lists). */
  custom_fields: Record<string, string | number | boolean | string[] | null>;
  created_at: string;
  updated_at: string;
  account: StaffAccount | null;
  last_status_change: {
    id: number;
    action: "disabled" | "enabled";
    effective_date: string;
    reason: string | null;
    created_at: string;
  } | null;
}

export interface SignedUrl {
  url: string;
  expires_at: string;
}

export interface StaffDocument {
  id: number;
  staff_id: number;
  title: string;
  file_id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
}

export interface TimelineEntry {
  id: number;
  staff_id: number;
  title: string;
  entry_date: string;
  description: string | null;
  file_id: number | null;
  visible_to_staff: boolean;
  created_at: string;
}

export interface ImportRowError {
  row: number;
  field: string | null;
  message: string;
}
export interface StaffImportReport {
  dry_run: boolean;
  total_rows: number;
  valid_rows: number;
  created: number;
  errors: ImportRowError[];
  created_ids: number[];
}

export interface HrSettings {
  weekend_days: number[];
  payroll_tax_percent: string;
  employee_id_prefix: string;
  leave_notification_email: string | null;
  /** Expense head for salaries posted when a payslip is paid (null = "Salaries", auto-created). */
  salary_expense_head_id: number | null;
}

/* ---------------------------------- Attendance ---------------------------------- */

export interface AttendanceType {
  id: number;
  name: string;
  code: string;
  category: AttendanceCategory;
  is_active: boolean;
  sort_order: number;
}

export interface AttendanceGridRow {
  staff_id: number;
  employee_id: string;
  full_name: string;
  department: string | null;
  designation: string | null;
  role: string | null;
  attendance_id: number | null;
  attendance_type_id: number | null;
  in_time: string | null;
  out_time: string | null;
  remark: string | null;
  on_leave: boolean;
}

export interface AttendanceGrid {
  date: string;
  is_weekend: boolean;
  already_marked: boolean;
  types: AttendanceType[];
  rows: AttendanceGridRow[];
}

export interface AttendanceEntryInput {
  staff_id: number;
  attendance_type_id: number;
  in_time?: string | null;
  out_time?: string | null;
  remark?: string | null;
}

export interface AttendanceReport {
  year: number;
  month: number;
  days_in_month: number;
  types: AttendanceType[];
  rows: {
    staff_id: number;
    employee_id: string;
    full_name: string;
    department: string | null;
    days: Record<string, string>;
    counts: Record<string, number>;
  }[];
}

/* ------------------------------------ Leave ------------------------------------ */

export interface LeaveType {
  id: number;
  name: string;
  is_paid: boolean;
  is_active: boolean;
}

export interface Allocation {
  id: number;
  academic_year_id: number;
  leave_type_id: number;
  leave_type_name: string;
  staff_id: number | null;
  role_id: number | null;
  days: string;
}

export interface LeaveBalance {
  leave_type_id: number;
  leave_type_name: string;
  is_paid: boolean;
  allocated: string;
  used: string;
  pending: string;
  available: string;
  source: "staff" | "role" | "none";
}

export interface LeaveBalances {
  staff_id: number;
  academic_year_id: number;
  balances: LeaveBalance[];
}

export interface LeaveRequest {
  id: number;
  staff_id: number;
  staff_name: string;
  employee_id: string;
  leave_type_id: number;
  leave_type_name: string;
  is_paid: boolean;
  academic_year_id: number;
  start_date: string;
  end_date: string;
  days: string;
  reason: string | null;
  status: LeaveStatus;
  decision_note: string | null;
  decided_by_id: number | null;
  decided_at: string | null;
  applied_by_id: number | null;
  attachment_file_id: number | null;
  created_at: string;
}

/** Sortable: start_date, created_at, status, id. */
export interface LeaveRequestListParams extends ListParams {
  staff_id?: number;
  status?: LeaveStatus;
  leave_type_id?: number;
}

export interface WorkingDays {
  start_date: string;
  end_date: string;
  days: number;
  weekend_days: number[];
  holidays_applied: boolean;
  /** School-wide holidays (attendance module) excluded from the range. */
  holidays?: string[];
}

/* ----------------------------------- Payroll ----------------------------------- */

export interface SalaryComponent {
  id: number;
  name: string;
  kind: ComponentKind;
  calc_type: CalcType;
  value: string;
  sort_order: number;
}

export interface SalaryStructure {
  staff_id: number;
  basic_salary: string;
  components: SalaryComponent[];
}

export interface PayslipLine {
  name: string;
  kind: ComponentKind;
  calc_type: CalcType;
  rate: string;
  amount: string;
}

export interface PayslipAmounts {
  basic: string;
  total_earnings: string;
  gross: string;
  working_days: number;
  lwp_days: string;
  lwp_deduction: string;
  total_other_deductions: string;
  tax_percent: string;
  tax: string;
  total_deductions: string;
  net: string;
  lines: PayslipLine[];
}

export interface PayrollPreviewItem extends PayslipAmounts {
  staff_id: number;
  employee_id: string;
  staff_name: string;
  department: string | null;
  designation: string | null;
  existing_payslip_id: number | null;
  existing_status: PayslipStatus | null;
  warnings: string[];
}

export interface PayrollPreview {
  year: number;
  month: number;
  items: PayrollPreviewItem[];
  total_gross: string;
  total_deductions: string;
  total_net: string;
}

export interface GenerateSkip {
  staff_id: number;
  reason: string;
}

export interface PayrollGenerateResult {
  created: number[];
  regenerated: number[];
  skipped: GenerateSkip[];
}

export interface BulkResult {
  done: number[];
  skipped: GenerateSkip[];
}

export interface Payslip extends Omit<PayslipAmounts, "lines"> {
  id: number;
  staff_id: number;
  year: number;
  month: number;
  status: PayslipStatus;
  staff_name: string;
  employee_id: string;
  department_id: number | null;
  department_name: string | null;
  designation_name: string | null;
  finalized_at: string | null;
  paid_on: string | null;
  payment_method: PaymentMethod | null;
  payment_reference: string | null;
  payment_note: string | null;
  /** Salary expense posted to the finance ledger when paid (cleared on revert). */
  expense_id?: number | null;
  created_at: string;
}

export interface PayslipDetail extends Payslip {
  lines: PayslipLine[];
}

/** Sortable: staff_name, employee_id, net, status, period, created_at, id. */
export interface PayslipListParams extends ListParams {
  year?: number;
  month?: number;
  status?: PayslipStatus;
  department_id?: number;
  staff_id?: number;
}

/* ----------------------------------- Reports ----------------------------------- */

export interface StaffReportRow {
  staff_id: number;
  employee_id: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  gender: Gender | null;
  department: string | null;
  designation: string | null;
  role: string | null;
  date_of_joining: string | null;
  contract_type: ContractType | null;
  basic_salary: string;
  is_active: boolean;
  leave_allocations: Record<string, string>;
}

export interface PayrollReport {
  rows: {
    payslip_id: number;
    staff_id: number;
    employee_id: string;
    staff_name: string;
    department: string | null;
    year: number;
    month: number;
    status: PayslipStatus;
    gross: string;
    total_deductions: string;
    tax: string;
    net: string;
    paid_on: string | null;
    payment_method: PaymentMethod | null;
  }[];
  by_department: {
    department: string | null;
    count: number;
    gross: string;
    total_deductions: string;
    net: string;
  }[];
  total_gross: string;
  total_deductions: string;
  total_net: string;
}

/* ------------------------------------ Forms ------------------------------------ */
// Messages are i18n keys of the shared `validation` namespace.

const optionalText = (max: number) => z.string().trim().max(max, "too_long");

export const masterFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  is_active: z.boolean(),
});
export type MasterFormValues = z.infer<typeof masterFormSchema>;

export const staffFormSchema = z
  .object({
    // Pattern (letters, digits, _ . / -) is enforced by the server.
    employee_id: z.string().trim().max(50, "too_long"),
    first_name: z.string().trim().min(1, "required").max(100, "too_long"),
    last_name: optionalText(100),
    father_name: optionalText(150),
    mother_name: optionalText(150),
    gender: z.string(),
    date_of_birth: z.string(),
    marital_status: z.string(),
    email: z.union([z.literal(""), z.string().trim().email("invalid_email").max(255, "too_long")]),
    phone: optionalText(30),
    emergency_phone: optionalText(30),
    current_address: optionalText(2000),
    permanent_address: optionalText(2000),
    department_id: z.number().nullable(),
    designation_id: z.number().nullable(),
    qualification: optionalText(2000),
    work_experience: optionalText(2000),
    date_of_joining: z.string(),
    date_of_leaving: z.string(),
    contract_type: z.string(),
    work_shift: optionalText(50),
    work_location: optionalText(100),
    basic_salary: optionalMoneySchema,
    epf_no: optionalText(50),
    bank_account_name: optionalText(150),
    bank_account_no: optionalText(50),
    bank_name: optionalText(150),
    bank_branch: optionalText(150),
    bank_ifsc: optionalText(20),
    note: optionalText(5000),
  })
  .refine(
    (v) => !v.date_of_joining || !v.date_of_leaving || v.date_of_leaving >= v.date_of_joining,
    {
      path: ["date_of_leaving"],
      message: "end_before_start",
    },
  );
export type StaffFormValues = z.infer<typeof staffFormSchema>;

export const leaveRequestFormSchema = z
  .object({
    leave_type_id: z
      .number()
      .nullable()
      .refine((v) => v !== null && v > 0, "required"),
    start_date: z.string().min(1, "required"),
    end_date: z.string().min(1, "required"),
    reason: optionalText(2000),
  })
  .refine((v) => !v.start_date || !v.end_date || v.end_date >= v.start_date, {
    path: ["end_date"],
    message: "end_before_start",
  });
export type LeaveRequestFormValues = z.infer<typeof leaveRequestFormSchema>;

export const salaryComponentSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  kind: z.enum(["earning", "deduction"]),
  calc_type: z.enum(["fixed", "percent_of_basic"]),
  value: moneySchema,
}); // "percent_of_basic" <= 100 is enforced by the server.
export const salaryStructureFormSchema = z.object({
  basic_salary: moneySchema,
  components: z.array(salaryComponentSchema).max(50),
});
export type SalaryStructureFormValues = z.infer<typeof salaryStructureFormSchema>;

export const paymentFormSchema = z.object({
  payment_method: z.enum(["cash", "cheque", "bank_transfer", "online"]),
  paid_on: z.string().min(1, "required"),
  reference: optionalText(100),
  note: optionalText(2000),
});
export type PaymentFormValues = z.infer<typeof paymentFormSchema>;

export const disableFormSchema = z.object({
  reason: z.string().trim().min(1, "required").max(1000, "too_long"),
  effective_date: z.string().min(1, "required"),
});
export type DisableFormValues = z.infer<typeof disableFormSchema>;

export const accountFormSchema = z.object({
  // Allowed characters are enforced by the server (users.schemas.USERNAME_PATTERN).
  username: z.string().trim().min(1, "required").max(100, "too_long"),
  password: z.string().min(8, "password_min").max(128, "too_long"),
  role_id: z
    .number()
    .nullable()
    .refine((v) => v !== null && v > 0, "required"),
  must_change_password: z.boolean(),
});
export type AccountFormValues = z.infer<typeof accountFormSchema>;
