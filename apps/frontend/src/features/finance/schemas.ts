import { z } from "zod";

import { moneySchema } from "@/components/form";
import type { StudentFeeAccount } from "@/features/fees/schemas";
import type { Page } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/finance/schemas.py */

export type LedgerKind = "income" | "expense";

export interface Head {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
}

export interface Entry {
  id: number;
  head_id: number;
  head_name: string;
  name: string;
  invoice_no: string | null;
  entry_date: string;
  amount: string;
  note: string | null;
  attachment_file_id: number | null;
  attachment_name: string | null;
  created_by_id: number | null;
  created_at: string;
}

export interface EntryPage extends Page<Entry> {
  total_amount: string;
}

export interface Attachment {
  file_id: number;
  original_name: string;
  size_bytes: number;
  content_type: string;
}

export interface EntryInput {
  head_id: number;
  name: string;
  invoice_no: string | null;
  entry_date: string;
  amount: string;
  note: string | null;
  attachment_file_id: number | null;
}

export const entryFormSchema = z.object({
  head_id: z.number({ error: "required" }).int().positive("required"),
  name: z.string().trim().min(1, "required").max(150, "too_long"),
  invoice_no: z.string().trim().max(50, "too_long"),
  entry_date: z.string().min(1, "required"),
  amount: moneySchema,
  note: z.string().trim().max(2000, "too_long"),
  attachment_file_id: z.number().nullable(),
});
export type EntryFormValues = z.infer<typeof entryFormSchema>;

export interface GroupTotal {
  key: string;
  label: string;
  count: number;
  amount: string;
}

export interface FeeCollectionRow {
  payment_id: number;
  receipt_no: string;
  paid_at: string;
  student_name: string;
  admission_no: string;
  class_section_label: string | null;
  method: string;
  source: string;
  provider: string | null;
  collected_by: string | null;
  reference: string | null;
  amount: string;
}

export interface FeeCollectionReport {
  rows: FeeCollectionRow[];
  groups: GroupTotal[];
  count: number;
  total: string;
  reversed_count: number;
  reversed_total: string;
}

export interface DailyCollectionReport {
  rows: { day: string; count: number; total: string; by_method: Record<string, string> }[];
  total: string;
}

export interface BalanceReport {
  as_of: string;
  rows: {
    student_id: number;
    admission_no: string;
    full_name: string;
    class_section_label: string;
    total_amount: string;
    total_discount: string;
    total_paid: string;
    balance: string;
    overdue_balance: string;
    accrued_fine: string;
  }[];
  by_class: GroupTotal[];
  total_amount: string;
  total_paid: string;
  total_balance: string;
  total_accrued_fine: string;
}

export interface LedgerReport {
  rows: {
    id: number;
    entry_date: string;
    head_name: string;
    name: string;
    invoice_no: string | null;
    amount: string;
  }[];
  by_head: GroupTotal[];
  total: string;
}

export interface IncomeExpenseReport {
  income_by_head: GroupTotal[];
  expense_by_head: GroupTotal[];
  fee_collections: string;
  total_income: string;
  total_income_including_fees: string;
  total_expense: string;
  net: string;
  months: {
    month: string;
    income: string;
    fee_collections: string;
    expense: string;
    net: string;
  }[];
}

export interface FeeStatement {
  account: StudentFeeAccount;
  payments: {
    payment_id: number;
    receipt_no: string;
    paid_at: string;
    method: string;
    status: string;
    amount: string;
  }[];
  total_paid: string;
}
