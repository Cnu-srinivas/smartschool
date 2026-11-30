import { z } from "zod";

import { moneySchema } from "@/components/form";
import type { FineRule, FineRuleFormValues } from "@/features/fees/schemas";
import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/transport/schemas.py */

export type { FineRule };

export interface TransportVehicle {
  id: number;
  vehicle_no: string;
  model: string | null;
  manufacture_year: number | null;
  registration_no: string | null;
  chassis_no: string | null;
  capacity: number;
  driver_name: string | null;
  driver_licence: string | null;
  driver_phone: string | null;
  note: string | null;
  is_active: boolean;
  document_count: number;
  assigned_students: number;
  created_at: string;
}

export interface TransportVehicleDocument {
  id: number;
  vehicle_id: number;
  title: string;
  file_id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
}

export interface SignedUrl {
  url: string;
  expires_at: string;
}

export interface TransportRoute {
  id: number;
  title: string;
  description: string | null;
  is_active: boolean;
  stop_count: number;
  vehicle_count: number;
  assigned_students: number;
  created_at: string;
}

export interface TransportPickupPoint {
  id: number;
  name: string;
  address: string | null;
  latitude: string | null;
  longitude: string | null;
  route_count: number;
  created_at: string;
}

export interface TransportRouteStop {
  id: number;
  route_id: number;
  route_title: string;
  pickup_point_id: number;
  pickup_point_name: string;
  address: string | null;
  latitude: string | null;
  longitude: string | null;
  stop_order: number;
  pickup_time: string | null;
  drop_time: string | null;
  distance_km: string | null;
  assigned_students: number;
}

export interface TransportRouteVehicle {
  id: number;
  academic_year_id: number;
  route_id: number;
  route_title: string;
  vehicle_id: number;
  vehicle_no: string;
  vehicle_model: string | null;
  capacity: number;
  driver_name: string | null;
  driver_phone: string | null;
  assigned_students: number;
}

export interface TransportFeeMonth {
  id: number;
  month: string;
  due_date: string;
  fine_rule: FineRule;
  billed_lines: number;
}

export interface TransportPointFee {
  pickup_point_id: number;
  pickup_point_name: string;
  amount: string | null;
  route_titles: string[];
  assigned_students: number;
}

export interface TransportFeeMaster {
  academic_year_id: number;
  academic_year_name: string;
  year_start: string;
  year_end: string;
  available_months: string[];
  months: TransportFeeMonth[];
  pickup_point_fees: TransportPointFee[];
}

export type AssignmentStatus = "active" | "changed" | "cancelled";

export interface TransportAssignment {
  id: number;
  student_id: number;
  student_name: string;
  admission_no: string;
  enrollment_id: number;
  class_section_label: string;
  academic_year_id: number;
  route_id: number;
  route_title: string;
  pickup_point_id: number;
  pickup_point_name: string;
  vehicle_id: number | null;
  vehicle_no: string | null;
  start_date: string;
  end_date: string | null;
  status: AssignmentStatus;
  note: string | null;
  monthly_fee: string | null;
  created_at: string;
}

export interface TransportSyncResult {
  students: number;
  created: number;
  updated: number;
  removed: number;
  unchanged: number;
  kept_locked: number;
  missing_fee_points: string[];
}

export interface TransportAssignmentResult {
  assignment: TransportAssignment;
  sync: TransportSyncResult;
}

export type FeeLineStatus = "paid" | "partial" | "unpaid" | "void";

export interface TransportFeeLine {
  month: string;
  assignment_id: number;
  pickup_point_id: number;
  pickup_point_name: string;
  fee_invoice_line_id: number;
  invoice_id: number;
  description: string;
  amount: string;
  discount_amount: string;
  paid_amount: string;
  balance: string;
  due_date: string;
  status: FeeLineStatus;
  locked: boolean;
}

export interface TransportStudentRow {
  student_id: number;
  enrollment_id: number;
  admission_no: string;
  student_name: string;
  class_section_id: number;
  class_section_label: string;
  roll_no: string | null;
  assignment: TransportAssignment | null;
  billed_total: string;
  paid_total: string;
  balance: string;
}

export interface TransportStudentDetail {
  student_id: number;
  enrollment_id: number | null;
  admission_no: string;
  student_name: string;
  class_section_label: string | null;
  academic_year_id: number;
  assignments: TransportAssignment[];
  fee_lines: TransportFeeLine[];
  billed_total: string;
  paid_total: string;
  balance: string;
}

export interface TransportReportRow {
  assignment_id: number;
  student_id: number;
  admission_no: string;
  student_name: string;
  class_section_label: string;
  guardian_name: string | null;
  guardian_phone: string | null;
  route_title: string;
  pickup_point_name: string;
  stop_order: number | null;
  pickup_time: string | null;
  drop_time: string | null;
  distance_km: string | null;
  vehicle_no: string | null;
  driver_name: string | null;
  driver_phone: string | null;
  monthly_fee: string | null;
  start_date: string;
  end_date: string | null;
}

export type SummaryGroup = "route" | "pickup_point" | "vehicle";

export interface TransportSummaryRow {
  id: number | null;
  label: string;
  students: number;
  vehicles: number;
  capacity: number | null;
  monthly_fee: string | null;
}

export interface TransportSummary {
  academic_year_id: number;
  as_of: string;
  group_by: SummaryGroup;
  rows: TransportSummaryRow[];
  total_students: number;
}

export interface TransportPortalStop {
  stop_order: number;
  pickup_point_name: string;
  pickup_time: string | null;
  drop_time: string | null;
  distance_km: string | null;
  is_mine: boolean;
}

export interface TransportPortalVehicle {
  vehicle_no: string;
  model: string | null;
  driver_name: string | null;
  driver_phone: string | null;
}

export interface TransportPortalView {
  student_id: number;
  academic_year_id: number;
  academic_year_name: string;
  assignment: {
    route_title: string;
    pickup_point_name: string;
    pickup_point_address: string | null;
    latitude: string | null;
    longitude: string | null;
    pickup_time: string | null;
    drop_time: string | null;
    distance_km: string | null;
    start_date: string;
    end_date: string | null;
    monthly_fee: string | null;
  } | null;
  vehicles: TransportPortalVehicle[];
  stops: TransportPortalStop[];
}

/* ------------------------------- list params -------------------------------- */

export interface ActiveListParams extends ListParams {
  is_active?: boolean;
}

export interface StopListParams extends ListParams {
  route_id?: number;
  pickup_point_id?: number;
}

export interface RouteVehicleListParams extends ListParams {
  route_id?: number;
  vehicle_id?: number;
}

export interface StudentListParams extends ListParams {
  class_section_id?: number;
  route_id?: number;
  assigned?: boolean;
}

export interface ReportParams extends ListParams {
  as_of?: string;
  class_section_id?: number;
  route_id?: number;
  pickup_point_id?: number;
  vehicle_id?: number;
}

/* ---------------------------------- forms ----------------------------------- */

// Messages are i18n keys of the shared `validation` namespace.
const optionalText = (max: number) => z.string().trim().max(max, "too_long");
const DECIMAL_RE = /^-?\d{1,3}(\.\d{1,6})?$/;
const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

export const vehicleFormSchema = z.object({
  vehicle_no: z.string().trim().min(1, "required").max(30, "too_long"),
  model: optionalText(100),
  manufacture_year: z
    .number()
    .int()
    .min(1950, "invalid_number")
    .max(2100, "invalid_number")
    .nullable(),
  registration_no: optionalText(50),
  chassis_no: optionalText(50),
  capacity: z
    .number({ error: "required" })
    .int("invalid_number")
    .min(1, "invalid_number")
    .max(500, "invalid_number"),
  driver_name: optionalText(150),
  driver_licence: optionalText(50),
  driver_phone: optionalText(30),
  note: optionalText(2000),
  is_active: z.boolean(),
});
export type VehicleFormValues = z.infer<typeof vehicleFormSchema>;

export const routeFormSchema = z.object({
  title: z.string().trim().min(1, "required").max(100, "too_long"),
  description: optionalText(2000),
  is_active: z.boolean(),
});
export type RouteFormValues = z.infer<typeof routeFormSchema>;

export const pickupPointFormSchema = z
  .object({
    name: z.string().trim().min(1, "required").max(150, "too_long"),
    address: optionalText(2000),
    latitude: z
      .string()
      .trim()
      .refine(
        (v) => v === "" || (DECIMAL_RE.test(v) && Math.abs(Number(v)) <= 90),
        "invalid_number",
      ),
    longitude: z
      .string()
      .trim()
      .refine(
        (v) => v === "" || (DECIMAL_RE.test(v) && Math.abs(Number(v)) <= 180),
        "invalid_number",
      ),
  })
  .refine((v) => (v.latitude === "") === (v.longitude === ""), {
    path: ["longitude"],
    message: "required",
  });
export type PickupPointFormValues = z.infer<typeof pickupPointFormSchema>;

export const stopFormSchema = z.object({
  pickup_point_id: z.number({ error: "required" }).int().positive("required"),
  pickup_time: z.string().refine((v) => v === "" || TIME_RE.test(v), "invalid_number"),
  drop_time: z.string().refine((v) => v === "" || TIME_RE.test(v), "invalid_number"),
  distance_km: z
    .string()
    .refine((v) => v === "" || /^\d{1,5}(\.\d{1,2})?$/.test(v), "invalid_number"),
});
export type StopFormValues = z.infer<typeof stopFormSchema>;

export const routeVehicleFormSchema = z.object({
  route_id: z.number({ error: "required" }).int().positive("required"),
  vehicle_id: z.number({ error: "required" }).int().positive("required"),
});
export type RouteVehicleFormValues = z.infer<typeof routeVehicleFormSchema>;

export const assignFormSchema = z.object({
  route_id: z.number({ error: "required" }).int().positive("required"),
  pickup_point_id: z.number({ error: "required" }).int().positive("required"),
  // 0 = no specific vehicle.
  vehicle_id: z.number().int().min(0),
  date: z.string().min(1, "required"),
  note: optionalText(2000),
});
export type AssignFormValues = z.infer<typeof assignFormSchema>;

export const cancelFormSchema = z.object({
  effective_date: z.string().min(1, "required"),
  note: optionalText(2000),
});
export type CancelFormValues = z.infer<typeof cancelFormSchema>;

export const pointFeesFormSchema = z.object({
  fees: z.array(
    z.object({
      pickup_point_id: z.number(),
      amount: z.union([z.literal(""), moneySchema]),
    }),
  ),
});
export type PointFeesFormValues = z.infer<typeof pointFeesFormSchema>;

/** "HH:MM:SS" (API) → "HH:MM" (input) and back. */
export function timeToInput(value: string | null | undefined): string {
  return value ? value.slice(0, 5) : "";
}

export function timeFromInput(value: string): string | null {
  return value ? `${value}:00` : null;
}

export function blankToNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

/** First day of the month after `iso` ("2030-04-15" → "2030-05-01"). */
export function nextMonthStart(iso: string): string {
  const [y, m] = iso.split("-").map(Number) as [number, number];
  const year = m === 12 ? y + 1 : y;
  const month = m === 12 ? 1 : m + 1;
  return `${year}-${String(month).padStart(2, "0")}-01`;
}

/** Due date for a month: the given day, capped to the month's length. */
export function dueDateFor(monthIso: string, day: number): string {
  const [y, m] = monthIso.split("-").map(Number) as [number, number];
  const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
  return `${y}-${String(m).padStart(2, "0")}-${String(Math.min(Math.max(day, 1), last)).padStart(2, "0")}`;
}

/** Validation of a fine rule form value; returns a field-error key or null. */
export function fineError(fine: FineRuleFormValues): { path: string; message: string } | null {
  const money = /^\d{1,10}(\.\d{1,2})?$/;
  if ((fine.kind === "fixed" || fine.kind === "per_day") && !money.test(fine.amount))
    return { path: "fine.amount", message: "invalid_amount" };
  if (fine.kind === "percentage") {
    const value = Number(fine.percent);
    if (!/^\d{1,3}(\.\d{1,2})?$/.test(fine.percent) || value <= 0)
      return { path: "fine.percent", message: "invalid_number" };
    if (value > 100) return { path: "fine.percent", message: "percent_max" };
  }
  if (fine.kind === "per_day" && fine.cap !== "" && !money.test(fine.cap))
    return { path: "fine.cap", message: "invalid_amount" };
  return null;
}
