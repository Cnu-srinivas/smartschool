import { z } from "zod";

import { moneySchema } from "@/components/form";
import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/inventory/schemas.py (snake_case, money as decimal strings). */

export type MovementType = "in" | "issue" | "return" | "adjustment";
export type RecipientType = "staff" | "student" | "department";
export type IssueStatus = "issued" | "returned" | "cancelled";

/* --------------------------------- Masters --------------------------------- */

export interface Category {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  item_count: number;
}

export interface Store {
  id: number;
  name: string;
  code: string;
  description: string | null;
  is_active: boolean;
}

export interface Supplier {
  id: number;
  name: string;
  phone: string | null;
  email: string | null;
  address: string | null;
  contact_person_name: string | null;
  contact_person_phone: string | null;
  contact_person_email: string | null;
  description: string | null;
  is_active: boolean;
}

export interface MasterListParams extends ListParams {
  is_active?: boolean;
}

/** InventoryItemRead. Sortable: name, category_name, reorder_level, quantity, created_at. */
export interface Item {
  id: number;
  category_id: number;
  category_name: string;
  name: string;
  unit: string;
  reorder_level: number;
  description: string | null;
  is_active: boolean;
  quantity: number;
  low_stock: boolean;
}

export interface ItemListParams extends ListParams {
  category_id?: number;
  is_active?: boolean;
  low_stock?: boolean;
}

export interface StoreStock {
  store_id: number;
  store_name: string;
  store_code: string;
  quantity: number;
}

export interface ItemStock {
  item_id: number;
  item_name: string;
  unit: string;
  reorder_level: number;
  quantity: number;
  low_stock: boolean;
  stores: StoreStock[];
}

export interface LookupOption {
  id: number;
  name: string;
  code: string | null;
}

export interface Lookups {
  categories: LookupOption[];
  stores: LookupOption[];
  suppliers: LookupOption[];
}

export interface ItemOption {
  id: number;
  name: string;
  unit: string;
  category_id: number;
  category_name: string;
  available: number;
}

export interface RecipientOption {
  id: number;
  label: string;
  description: string | null;
}

/* ---------------------------------- Stock ---------------------------------- */

/** InventoryStockEntryRead. Sortable: entry_date, quantity, total_amount, item_name, created_at. */
export interface StockEntry {
  id: number;
  item_id: number;
  item_name: string;
  unit: string;
  category_name: string;
  store_id: number;
  store_name: string;
  supplier_id: number | null;
  supplier_name: string | null;
  quantity: number;
  unit_price: string;
  total_amount: string;
  entry_date: string;
  reference: string | null;
  description: string | null;
  attachment_file_id: number | null;
  attachment_name: string | null;
  created_at: string;
}

export interface StockEntryListParams extends ListParams {
  item_id?: number;
  store_id?: number;
  supplier_id?: number;
  category_id?: number;
  date_from?: string;
  date_to?: string;
}

export interface Movement {
  id: number;
  item_id: number;
  item_name: string;
  store_id: number;
  store_name: string;
  movement_type: MovementType;
  quantity: number;
  movement_date: string;
  stock_entry_id: number | null;
  issue_id: number | null;
  note: string | null;
  created_by: string | null;
  created_at: string;
}

export interface MovementListParams extends ListParams {
  item_id?: number;
  store_id?: number;
  movement_type?: MovementType;
  date_from?: string;
  date_to?: string;
}

/* ---------------------------------- Issues ---------------------------------- */

/** InventoryIssueRead. Sortable: issued_on, expected_return_on, quantity, item_name, status. */
export interface Issue {
  id: number;
  item_id: number;
  item_name: string;
  unit: string;
  category_name: string;
  store_id: number;
  store_name: string;
  quantity: number;
  returned_quantity: number;
  outstanding: number;
  recipient_type: RecipientType;
  recipient_id: number;
  recipient_name: string;
  issued_on: string;
  expected_return_on: string | null;
  returned_on: string | null;
  status: IssueStatus;
  overdue: boolean;
  note: string | null;
  issued_by: string | null;
  created_at: string;
}

export interface IssueListParams extends ListParams {
  status?: IssueStatus;
  item_id?: number;
  store_id?: number;
  recipient_type?: RecipientType;
  overdue?: boolean;
}

/* ---------------------------------- Reports ---------------------------------- */

export interface StockReportRow {
  item_id: number;
  item_name: string;
  category_name: string;
  unit: string;
  reorder_level: number;
  opening: number;
  stock_in: number;
  issued: number;
  returned: number;
  adjusted: number;
  closing: number;
  low_stock: boolean;
}

export interface InventoryReportParams extends ListParams {
  date_from?: string;
  date_to?: string;
  store_id?: number;
  supplier_id?: number;
  category_id?: number;
  recipient_type?: RecipientType;
  status?: IssueStatus;
  overdue?: boolean;
}

/* ----------------------------------- Forms ----------------------------------- */

const text = (max: number) => z.string().trim().max(max, "too_long");
const optionalEmail = z
  .string()
  .trim()
  .max(255, "too_long")
  .refine((v) => v === "" || z.email().safeParse(v).success, "invalid_email");
const positiveInt = z
  .number({ error: "required" })
  .int("invalid_number")
  .min(1, "invalid_number")
  .max(1_000_000, "invalid_number");
const id = z.number({ error: "required" }).int().positive("required");

export const categoryFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  description: text(2000),
  is_active: z.boolean(),
});
export type CategoryFormValues = z.infer<typeof categoryFormSchema>;

export const storeFormSchema = categoryFormSchema.extend({
  code: z
    .string()
    .trim()
    .min(1, "required")
    .max(50, "too_long")
    .regex(/^[A-Za-z0-9][A-Za-z0-9_-]*$/, "invalid_code"),
});
export type StoreFormValues = z.infer<typeof storeFormSchema>;

export const supplierFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(150, "too_long"),
  phone: text(30),
  email: optionalEmail,
  address: text(2000),
  contact_person_name: text(150),
  contact_person_phone: text(30),
  contact_person_email: optionalEmail,
  description: text(2000),
  is_active: z.boolean(),
});
export type SupplierFormValues = z.infer<typeof supplierFormSchema>;

export const itemFormSchema = z.object({
  category_id: id,
  name: z.string().trim().min(1, "required").max(150, "too_long"),
  unit: z.string().trim().min(1, "required").max(30, "too_long"),
  reorder_level: z
    .number({ error: "required" })
    .int("invalid_number")
    .min(0, "invalid_number")
    .max(1_000_000, "invalid_number"),
  description: text(2000),
  is_active: z.boolean(),
});
export type ItemFormValues = z.infer<typeof itemFormSchema>;

export const stockEntryFormSchema = z.object({
  item_id: id,
  store_id: id,
  supplier_id: z.number().int().positive().nullable(),
  quantity: positiveInt,
  unit_price: moneySchema,
  entry_date: z.string({ error: "required" }).min(1, "required"),
  reference: text(100),
  description: text(2000),
});
export type StockEntryFormValues = z.infer<typeof stockEntryFormSchema>;

export const adjustmentFormSchema = z.object({
  item_id: id,
  store_id: id,
  direction: z.enum(["remove", "add"]),
  quantity: positiveInt,
  adjustment_date: z.string({ error: "required" }).min(1, "required"),
  reason: z.string().trim().min(1, "required").max(500, "too_long"),
});
export type AdjustmentFormValues = z.infer<typeof adjustmentFormSchema>;

export const issueFormSchema = z
  .object({
    item_id: id,
    store_id: id,
    quantity: positiveInt,
    recipient_type: z.enum(["staff", "student", "department"]),
    recipient_id: id,
    issued_on: z.string({ error: "required" }).min(1, "required"),
    expected_return_on: z.string().nullable(),
    note: text(500),
  })
  .refine((v) => !v.expected_return_on || v.expected_return_on >= v.issued_on, {
    path: ["expected_return_on"],
    message: "end_before_start",
  });
export type IssueFormValues = z.infer<typeof issueFormSchema>;

export const returnFormSchema = z.object({
  quantity: positiveInt,
  returned_on: z.string().nullable(),
  note: text(500),
});
export type ReturnFormValues = z.infer<typeof returnFormSchema>;

export function emptyToNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

/** Signed adjustment quantity sent to the API. */
export function signedQuantity(values: Pick<AdjustmentFormValues, "direction" | "quantity">) {
  return values.direction === "remove" ? -values.quantity : values.quantity;
}
