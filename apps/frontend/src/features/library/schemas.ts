import { z } from "zod";

import { moneySchema, optionalMoneySchema } from "@/components/form";
import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/library/schemas.py (snake_case, money as decimal strings). */

export type MemberType = "student" | "staff";
export type CopyStatus = "available" | "issued" | "lost" | "damaged" | "withdrawn";
export type LoanStatus = "issued" | "returned" | "lost";
export type FineReason = "overdue" | "lost" | "damaged";
export type FineStatus = "unpaid" | "paid" | "waived";

/* --------------------------------- Books --------------------------------- */

/** LibraryBookRead. Sortable: title, author, subject, publisher, acquired_on, created_at, available_copies, total_copies. */
export interface Book {
  id: number;
  title: string;
  author: string | null;
  publisher: string | null;
  isbn: string | null;
  subject: string | null;
  rack_no: string | null;
  price: string | null;
  acquired_on: string | null;
  description: string | null;
  is_active: boolean;
  created_at: string;
  total_copies: number;
  available_copies: number;
  issued_copies: number;
}

export interface CopyLoanBrief {
  loan_id: number;
  member_id: number;
  member_name: string;
  card_no: string;
  issued_on: string;
  due_on: string;
}

export interface BookCopy {
  id: number;
  book_id: number;
  accession_no: string;
  barcode: string | null;
  status: CopyStatus;
  acquired_on: string | null;
  price: string | null;
  note: string | null;
  created_at: string;
  has_history: boolean;
  current_loan: CopyLoanBrief | null;
}

export interface BookDetail extends Book {
  copies: BookCopy[];
}

export interface BookListParams extends ListParams {
  subject?: string;
  is_active?: boolean;
  available_only?: boolean;
}

export interface CopyLookup {
  copy_id: number;
  accession_no: string;
  barcode: string | null;
  status: CopyStatus;
  book_id: number;
  book_title: string;
  author: string | null;
  rack_no: string | null;
  book_active: boolean;
}

export interface ImportRowError {
  row: number;
  field: string | null;
  message: string;
}

export interface BookImportReport {
  dry_run: boolean;
  total_rows: number;
  valid_rows: number;
  created: number;
  copies_created: number;
  errors: ImportRowError[];
  created_ids: number[];
}

const optionalText = (max: number) => z.string().trim().max(max, "too_long");
const intIn = (min: number, max: number) =>
  z
    .number({ error: "required" })
    .int("invalid_number")
    .min(min, "invalid_number")
    .max(max, "invalid_number");
const ISBN_RE = /^[0-9Xx][0-9Xx\- ]{9,19}$/;
const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9/_.\- ]*$/;

export const bookFormSchema = z.object({
  title: z.string().trim().min(1, "required").max(255, "too_long"),
  author: optionalText(255),
  publisher: optionalText(255),
  isbn: z
    .string()
    .trim()
    .refine((v) => v === "" || ISBN_RE.test(v), "invalid_code"),
  subject: optionalText(100),
  rack_no: optionalText(50),
  price: optionalMoneySchema,
  acquired_on: z.string().nullable(),
  description: optionalText(5000),
  is_active: z.boolean(),
  copy_count: intIn(0, 200),
});
export type BookFormValues = z.infer<typeof bookFormSchema>;

export const copiesFormSchema = z.object({
  count: intIn(1, 200),
  accession_numbers: z
    .string()
    .trim()
    .refine(
      (v) =>
        v === "" ||
        v
          .split(/[\n,;]+/)
          .map((s) => s.trim())
          .filter(Boolean)
          .every((s) => s.length <= 50 && CODE_RE.test(s)),
      "invalid_code",
    ),
  price: optionalMoneySchema,
  note: optionalText(500),
});
export type CopiesFormValues = z.infer<typeof copiesFormSchema>;

export function parseAccessionList(value: string): string[] {
  return value
    .split(/[\n,;]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export const copyFormSchema = z.object({
  accession_no: z
    .string()
    .trim()
    .min(1, "required")
    .max(50, "too_long")
    .regex(CODE_RE, "invalid_code"),
  barcode: optionalText(64),
  status: z.enum(["available", "damaged", "lost", "withdrawn"]),
  price: optionalMoneySchema,
  note: optionalText(500),
});
export type CopyFormValues = z.infer<typeof copyFormSchema>;

/* -------------------------------- Policies -------------------------------- */

export interface Policy {
  member_type: MemberType;
  max_books: number;
  loan_days: number;
  max_renewals: number;
  fine_per_day: string;
  max_fine: string | null;
  card_prefix: string;
  is_default: boolean;
}

export const policyFormSchema = z.object({
  max_books: intIn(0, 100),
  loan_days: intIn(1, 365),
  max_renewals: intIn(0, 20),
  fine_per_day: moneySchema,
  max_fine: optionalMoneySchema,
  card_prefix: z
    .string()
    .trim()
    .min(1, "required")
    .max(20, "too_long")
    .regex(/^[A-Za-z0-9][A-Za-z0-9_-]*$/, "invalid_code"),
});
export type PolicyFormValues = z.infer<typeof policyFormSchema>;

/* -------------------------------- Members -------------------------------- */

export interface Member {
  id: number;
  member_type: MemberType;
  student_id: number | null;
  staff_id: number | null;
  card_no: string;
  is_active: boolean;
  joined_on: string;
  note: string | null;
  full_name: string;
  member_code: string | null;
  class_section: string | null;
  person_active: boolean;
  open_loans: number;
  overdue_loans: number;
  unpaid_fines: string;
}

export interface MemberDetail extends Member {
  policy: Policy;
  can_borrow: boolean;
  blocked_reason: "membership_suspended" | "person_inactive" | "loan_limit_reached" | null;
}

export interface MemberListParams extends ListParams {
  member_type?: MemberType;
  is_active?: boolean;
  class_section_id?: number;
}

export interface StudentCandidate {
  student_id: number;
  full_name: string;
  admission_no: string;
  class_section_id: number;
  class_section: string;
  roll_no: string | null;
  member_id: number | null;
  card_no: string | null;
}

export interface StaffCandidate {
  staff_id: number;
  full_name: string;
  employee_id: string;
  department: string | null;
  designation: string | null;
  member_id: number | null;
  card_no: string | null;
}

export const memberCardSchema = z.object({
  card_no: z
    .string()
    .trim()
    .max(50, "too_long")
    .refine((v) => v === "" || CODE_RE.test(v), "invalid_code"),
});
export type MemberCardValues = z.infer<typeof memberCardSchema>;

/* --------------------------------- Loans --------------------------------- */

export interface FineBrief {
  id: number;
  reason: FineReason;
  amount: string;
  status: FineStatus;
}

/** LibraryLoanRead. Sortable: issued_on, due_on, returned_on, book_title, status. */
export interface Loan {
  id: number;
  copy_id: number;
  accession_no: string;
  book_id: number;
  book_title: string;
  author: string | null;
  member_id: number;
  member_type: MemberType;
  member_name: string;
  card_no: string;
  issued_on: string;
  due_on: string;
  returned_on: string | null;
  status: LoanStatus;
  renew_count: number;
  days_overdue: number;
  fine_estimate: string;
  fines: FineBrief[];
  note: string | null;
  return_note: string | null;
  issued_by: string | null;
}

export interface LoanListParams extends ListParams {
  status?: LoanStatus;
  member_id?: number;
  book_id?: number;
  member_type?: MemberType;
  overdue?: boolean;
}

export const issueFormSchema = z.object({
  member_id: z.number({ error: "required" }).int().positive("required"),
  code: z.string().trim().min(1, "required").max(64, "too_long"),
  due_on: z.string().nullable(),
  note: optionalText(500),
});
export type IssueFormValues = z.infer<typeof issueFormSchema>;

export const returnFormSchema = z
  .object({
    returned_on: z.string().nullable(),
    condition: z.enum(["good", "damaged"]),
    damage_charge: optionalMoneySchema,
    note: optionalText(500),
  })
  .refine((v) => v.condition === "damaged" || v.damage_charge === "", {
    path: ["damage_charge"],
    message: "invalid_amount",
  });
export type ReturnFormValues = z.infer<typeof returnFormSchema>;

export const lostFormSchema = z.object({
  reported_on: z.string().nullable(),
  charge: optionalMoneySchema,
  note: optionalText(500),
});
export type LostFormValues = z.infer<typeof lostFormSchema>;

/* --------------------------------- Fines --------------------------------- */

export interface Fine {
  id: number;
  loan_id: number;
  member_id: number;
  member_type: MemberType;
  member_name: string;
  card_no: string;
  book_title: string;
  accession_no: string;
  reason: FineReason;
  days_overdue: number | null;
  amount: string;
  status: FineStatus;
  settled_on: string | null;
  note: string | null;
  created_at: string;
}

export interface FineListParams extends ListParams {
  status?: FineStatus;
  member_id?: number;
}

export const waiveFormSchema = z.object({
  reason: z.string().trim().min(1, "required").max(500, "too_long"),
});
export type WaiveFormValues = z.infer<typeof waiveFormSchema>;

/* -------------------------------- Reports -------------------------------- */

export type LoanReportKind = "issued" | "due" | "history";

export interface LoanReportRow {
  loan_id: number;
  book_title: string;
  author: string | null;
  isbn: string | null;
  accession_no: string;
  member_type: MemberType;
  member_name: string;
  member_code: string | null;
  card_no: string;
  class_section: string | null;
  issued_on: string;
  due_on: string;
  returned_on: string | null;
  status: LoanStatus;
  days_overdue: number;
  fine_estimate: string;
  fines_charged: string;
}

export interface InventoryReportRow {
  book_id: number;
  title: string;
  author: string | null;
  isbn: string | null;
  subject: string | null;
  rack_no: string | null;
  acquired_on: string | null;
  price: string | null;
  total_copies: number;
  available: number;
  issued: number;
  lost: number;
  damaged: number;
  withdrawn: number;
}

export interface LibraryReportParams extends ListParams {
  date_from?: string;
  date_to?: string;
  member_type?: MemberType;
  status?: LoanStatus;
  overdue_only?: boolean;
  subject?: string;
}

/* --------------------------------- Portal --------------------------------- */

export interface PortalSummary {
  is_member: boolean;
  card_no: string | null;
  joined_on: string | null;
  member_active: boolean;
  max_books: number | null;
  loan_days: number | null;
  open_loans: number;
  overdue_loans: number;
  unpaid_fines: string;
}

export interface PortalLoan {
  id: number;
  book_title: string;
  author: string | null;
  accession_no: string;
  issued_on: string;
  due_on: string;
  returned_on: string | null;
  status: LoanStatus;
  renew_count: number;
  days_overdue: number;
  fine_estimate: string;
}

export interface PortalFine {
  id: number;
  book_title: string;
  reason: FineReason;
  days_overdue: number | null;
  amount: string;
  status: FineStatus;
  settled_on: string | null;
  created_at: string;
}

export interface CatalogBook {
  id: number;
  title: string;
  author: string | null;
  publisher: string | null;
  isbn: string | null;
  subject: string | null;
  rack_no: string | null;
  total_copies: number;
  available_copies: number;
}

/* --------------------------------- Helpers --------------------------------- */

/** Status shown for a loan: open loans past their due date are "overdue". */
export function loanDisplayStatus(loan: { status: LoanStatus; days_overdue: number }): string {
  if (loan.status === "issued" && loan.days_overdue > 0) return "overdue";
  return loan.status;
}

export function emptyToNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}
