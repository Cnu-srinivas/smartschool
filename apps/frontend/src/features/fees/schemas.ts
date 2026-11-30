import { z } from "zod";

import { moneySchema } from "@/components/form";
import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/fees/schemas.py */

export type FineRule =
  | { kind: "none" }
  | { kind: "fixed"; amount: string; grace_days?: number }
  | { kind: "percentage"; percent: string; grace_days?: number }
  | { kind: "per_day"; amount: string; cap?: string | null; grace_days?: number };

export interface FeeType {
  id: number;
  name: string;
  code: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
}

export interface FeeGroup {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
}

export interface StructureLine {
  id: number;
  fee_type_id: number;
  fee_type_name: string;
  amount: string;
  due_date: string;
  fine_rule: FineRule;
}

export interface FeeStructure {
  id: number;
  fee_group_id: number;
  fee_group_name: string;
  academic_year_id: number;
  class_id: number | null;
  class_section_id: number | null;
  target_label: string;
  is_active: boolean;
  total_amount: string;
  assigned_count: number;
  lines: StructureLine[];
  created_at: string;
}

export interface FeeDiscount {
  id: number;
  name: string;
  code: string;
  description: string | null;
  kind: "fixed" | "percentage";
  value: string;
  fee_type_ids: number[];
  valid_from: string | null;
  valid_until: string | null;
  max_uses: number | null;
  used_count: number;
  is_active: boolean;
  created_at: string;
}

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
  fine_rule: FineRule;
  accrued_fine: string;
  is_overdue: boolean;
}

export interface DiscountApplication {
  id: number;
  invoice_line_id: number;
  fee_discount_id: number;
  discount_name: string;
  amount: string;
  created_at: string;
}

export interface Invoice {
  id: number;
  invoice_no: string;
  student_id: number;
  enrollment_id: number;
  academic_year_id: number;
  kind: "regular" | "opening_balance";
  status: "active" | "cancelled";
  fee_structure_id: number | null;
  fee_group_id: number | null;
  carried_from_year_id: number | null;
  title: string;
  total_amount: string;
  total_discount: string;
  total_paid: string;
  total_balance: string;
  total_accrued_fine: string;
  as_of: string | null;
  lines: InvoiceLine[];
  discounts: DiscountApplication[];
  created_at: string;
}

export interface InvoiceSummary {
  id: number;
  invoice_no: string;
  student_id: number;
  student_name: string;
  admission_no: string;
  class_section_label: string;
  academic_year_id: number;
  kind: "regular" | "opening_balance";
  status: "active" | "cancelled";
  title: string;
  total_amount: string;
  total_balance: string;
  next_due_date: string | null;
  created_at: string;
}

export interface InvoiceListParams extends ListParams {
  student_id?: number;
  class_section_id?: number;
  fee_structure_id?: number;
  status?: "active" | "cancelled";
  only_due?: boolean;
}

export interface AssignmentCandidate {
  student_id: number;
  enrollment_id: number;
  admission_no: string;
  full_name: string;
  class_section_label: string;
  roll_no: string | null;
  already_assigned: boolean;
  invoice_id: number | null;
}

export interface AssignmentPreview {
  fee_structure_id: number;
  total_per_student: string;
  candidates: AssignmentCandidate[];
  to_create: number;
  already_assigned: number;
}

export interface AssignmentRequest {
  fee_structure_id: number;
  class_section_id?: number | null;
  student_ids?: number[] | null;
  fee_discount_ids?: number[];
}

export interface AssignmentResult {
  created: number;
  skipped: number;
  invoice_ids: number[];
}

export interface ResyncResult {
  updated_lines: number;
  added_lines: number;
  removed_lines: number;
  skipped_lines: number;
  invoices: number;
}

export interface StudentFeeSearchRow {
  student_id: number;
  enrollment_id: number | null;
  admission_no: string;
  full_name: string;
  class_section_label: string | null;
  total_balance: string;
  guardian_phone: string | null;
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

export const PAYMENT_METHODS = [
  "cash",
  "cheque",
  "bank_transfer",
  "card",
  "upi",
  "online",
] as const;
export type PaymentMethod = (typeof PAYMENT_METHODS)[number];
export const COUNTER_METHODS = PAYMENT_METHODS.filter((m) => m !== "online");

export interface Allocation {
  id: number;
  invoice_line_id: number;
  amount: string;
  description: string;
  invoice_id: number | null;
  kind: LineKind | null;
}

export interface Payment {
  id: number;
  receipt_no: string;
  academic_year_id: number;
  student_id: number;
  student_name: string;
  admission_no: string;
  class_section_label: string | null;
  amount: string;
  allocated_amount: string;
  unallocated_amount: string;
  currency: string;
  method: PaymentMethod;
  source: "counter" | "online" | "offline";
  status: "completed" | "reversed";
  reference: string | null;
  note: string | null;
  paid_at: string;
  collected_by_id: number | null;
  collected_by_name: string | null;
  provider: string | null;
  provider_payment_id: string | null;
  reversed_at: string | null;
  reversal_reason: string | null;
  allocations: Allocation[];
  created_at: string;
}

export interface PaymentListParams extends ListParams {
  date_from?: string;
  date_to?: string;
  method?: PaymentMethod;
  source?: "counter" | "online" | "offline";
  status?: "completed" | "reversed";
  student_id?: number;
}

export interface AllocationInput {
  line_id: number;
  amount: string;
  fine_amount: string;
}

export interface CollectPaymentBody {
  student_id: number;
  method: PaymentMethod;
  paid_on?: string | null;
  reference?: string | null;
  note?: string | null;
  allocations: AllocationInput[];
  expected_total?: string | null;
}

export interface CarryForwardRequest {
  from_academic_year_id: number;
  to_academic_year_id: number;
  class_section_id?: number | null;
  student_ids?: number[] | null;
  due_date?: string | null;
}

export interface CarryForwardRow {
  student_id: number;
  admission_no: string;
  full_name: string;
  from_class_section_label: string | null;
  to_enrollment_id: number | null;
  to_class_section_label: string | null;
  balance: string;
  already_carried: boolean;
  can_carry: boolean;
  reason: string | null;
}

export interface CarryForwardPreview {
  rows: CarryForwardRow[];
  total_balance: string;
  carriable: number;
}

export interface ReminderRule {
  id?: number;
  kind: "before" | "after";
  days: number;
  is_active: boolean;
  send_email: boolean;
  send_sms: boolean;
}

export interface ReminderRunResult {
  run_on: string;
  lines: number;
  students: number;
  emails: number;
  sms: number;
}

/* ------------------------------------ Forms ------------------------------------ */

const CODE_RE = /^[A-Za-z0-9_-]+$/;

export const feeTypeFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  code: z.string().trim().min(1, "required").max(30, "too_long").regex(CODE_RE, "invalid_code"),
  description: z.string().trim().max(1000, "too_long"),
  is_active: z.boolean(),
});
export type FeeTypeFormValues = z.infer<typeof feeTypeFormSchema>;

export const namedFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  description: z.string().trim().max(1000, "too_long"),
  is_active: z.boolean(),
});
export type NamedFormValues = z.infer<typeof namedFormSchema>;

export const fineRuleFormSchema = z.object({
  kind: z.enum(["none", "fixed", "percentage", "per_day"]),
  amount: z.string(),
  percent: z.string(),
  cap: z.string(),
  grace_days: z.number().int().min(0).max(365).nullable(),
});
export type FineRuleFormValues = z.infer<typeof fineRuleFormSchema>;

export const structureFormSchema = z.object({
  fee_group_id: z.number({ error: "required" }).int().positive("required"),
  target: z.enum(["class", "class_section"]),
  class_id: z.number().int().nullable(),
  class_section_id: z.number().int().nullable(),
  is_active: z.boolean(),
  lines: z
    .array(
      z.object({
        fee_type_id: z.number({ error: "required" }).int().positive("required"),
        amount: moneySchema,
        due_date: z.string().min(1, "required"),
        fine: fineRuleFormSchema,
      }),
    )
    .min(1, "required"),
});
export type StructureFormValues = z.infer<typeof structureFormSchema>;

export function fineFromForm(fine: FineRuleFormValues): FineRule {
  const grace_days = fine.grace_days ?? 0;
  switch (fine.kind) {
    case "fixed":
      return { kind: "fixed", amount: fine.amount, grace_days };
    case "percentage":
      return { kind: "percentage", percent: fine.percent, grace_days };
    case "per_day":
      return { kind: "per_day", amount: fine.amount, cap: fine.cap || null, grace_days };
    case "none":
      return { kind: "none" };
  }
}

export function fineToForm(rule: FineRule): FineRuleFormValues {
  return {
    kind: rule.kind,
    amount: rule.kind === "fixed" || rule.kind === "per_day" ? rule.amount : "",
    percent: rule.kind === "percentage" ? rule.percent : "",
    cap: rule.kind === "per_day" ? (rule.cap ?? "") : "",
    grace_days: rule.kind === "none" ? 0 : (rule.grace_days ?? 0),
  };
}

export const discountFormSchema = z
  .object({
    name: z.string().trim().min(1, "required").max(100, "too_long"),
    code: z.string().trim().min(1, "required").max(30, "too_long").regex(CODE_RE, "invalid_code"),
    description: z.string().trim().max(1000, "too_long"),
    kind: z.enum(["fixed", "percentage"]),
    value: moneySchema,
    fee_type_ids: z.array(z.number()),
    valid_from: z.string(),
    valid_until: z.string(),
    max_uses: z.number().int().positive().nullable(),
    is_active: z.boolean(),
  })
  .refine((v) => v.kind !== "percentage" || Number(v.value) <= 100, {
    path: ["value"],
    message: "percent_max",
  })
  .refine((v) => !v.valid_from || !v.valid_until || v.valid_until >= v.valid_from, {
    path: ["valid_until"],
    message: "end_before_start",
  });
export type DiscountFormValues = z.infer<typeof discountFormSchema>;
