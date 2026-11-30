import { z } from "zod";

import { moneySchema } from "@/components/form";
import { fineRuleFormSchema, type FineRule } from "@/features/fees/schemas";
import { fineError } from "@/features/transport/schemas";
import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/hostel/schemas.py */

export type HostelKind = "boys" | "girls" | "mixed";
export const HOSTEL_KINDS: readonly HostelKind[] = ["boys", "girls", "mixed"];

export interface Hostel {
  id: number;
  name: string;
  kind: HostelKind;
  address: string | null;
  intake: number | null;
  warden_staff_id: number | null;
  warden_name: string | null;
  phone: string | null;
  description: string | null;
  is_active: boolean;
  room_count: number;
  beds: number;
  occupied: number;
  created_at: string;
}

export interface HostelStaffOption {
  id: number;
  employee_id: string;
  full_name: string;
  is_active: boolean;
}

export interface HostelRoomType {
  id: number;
  name: string;
  description: string | null;
  room_count: number;
  created_at: string;
}

export interface HostelRoom {
  id: number;
  hostel_id: number;
  hostel_name: string;
  hostel_kind: HostelKind;
  room_type_id: number;
  room_type_name: string;
  room_no: string;
  floor: string | null;
  beds: number;
  cost_per_bed: string;
  description: string | null;
  is_active: boolean;
  occupied: number;
  available: number;
  created_at: string;
}

export type AllocationStatus = "active" | "vacated" | "transferred";

export interface HostelAllocation {
  id: number;
  student_id: number;
  student_name: string;
  admission_no: string;
  gender: string | null;
  enrollment_id: number;
  class_section_label: string;
  academic_year_id: number;
  hostel_id: number;
  hostel_name: string;
  room_id: number;
  room_no: string;
  room_type_name: string;
  bed_label: string | null;
  cost_per_bed: string;
  start_date: string;
  end_date: string | null;
  status: AllocationStatus;
  note: string | null;
  created_at: string;
}

export interface HostelSyncResult {
  students: number;
  created: number;
  updated: number;
  removed: number;
  unchanged: number;
  kept_locked: number;
  unpriced_rooms: string[];
}

export interface HostelAllocationResult {
  allocation: HostelAllocation;
  sync: HostelSyncResult;
}

export type HostelLineStatus = "paid" | "partial" | "unpaid" | "void";

export interface HostelFeeLine {
  period_start: string;
  label: string;
  allocation_id: number;
  room_id: number;
  room_no: string;
  fee_invoice_line_id: number;
  invoice_id: number;
  description: string;
  amount: string;
  discount_amount: string;
  paid_amount: string;
  balance: string;
  due_date: string;
  status: HostelLineStatus;
  locked: boolean;
}

export interface HostelStudentRow {
  student_id: number;
  enrollment_id: number;
  admission_no: string;
  student_name: string;
  gender: string | null;
  class_section_id: number;
  class_section_label: string;
  roll_no: string | null;
  allocation: HostelAllocation | null;
  billed_total: string;
  paid_total: string;
  balance: string;
}

export interface HostelStudentDetail {
  student_id: number;
  enrollment_id: number | null;
  admission_no: string;
  student_name: string;
  class_section_label: string | null;
  academic_year_id: number;
  allocations: HostelAllocation[];
  fee_lines: HostelFeeLine[];
  billed_total: string;
  paid_total: string;
  balance: string;
}

export interface HostelFeePeriod {
  id: number;
  label: string;
  start_date: string;
  end_date: string;
  due_date: string;
  fine_rule: FineRule;
  billed_lines: number;
}

export interface HostelFeeSchedule {
  academic_year_id: number;
  academic_year_name: string;
  year_start: string;
  year_end: string;
  periods: HostelFeePeriod[];
}

export interface HostelOccupancyRow {
  id: number;
  label: string;
  hostel_name: string;
  room_type_name: string | null;
  beds: number;
  occupied: number;
  available: number;
  occupancy_percent: string;
}

export interface HostelOccupancyReport {
  academic_year_id: number;
  as_of: string;
  group_by: "hostel" | "room";
  rows: HostelOccupancyRow[];
  total_beds: number;
  total_occupied: number;
}

export interface HostelReportRow {
  allocation_id: number;
  student_id: number;
  admission_no: string;
  student_name: string;
  gender: string | null;
  class_section_label: string;
  guardian_name: string | null;
  guardian_phone: string | null;
  hostel_name: string;
  room_no: string;
  floor: string | null;
  room_type_name: string;
  bed_label: string | null;
  cost_per_bed: string;
  start_date: string;
  end_date: string | null;
}

export interface HostelPortalView {
  student_id: number;
  academic_year_id: number;
  academic_year_name: string;
  allocation: {
    hostel_name: string;
    hostel_kind: HostelKind;
    hostel_address: string | null;
    hostel_phone: string | null;
    warden_name: string | null;
    room_no: string;
    floor: string | null;
    room_type_name: string;
    bed_label: string | null;
    beds: number;
    roommates: number;
    cost_per_bed: string;
    start_date: string;
    end_date: string | null;
  } | null;
}

/* ------------------------------- list params -------------------------------- */

export interface HostelListParams extends ListParams {
  is_active?: boolean;
  kind?: HostelKind;
}

export interface RoomListParams extends ListParams {
  hostel_id?: number;
  room_type_id?: number;
  is_active?: boolean;
  available?: boolean;
}

export interface HostelStudentParams extends ListParams {
  class_section_id?: number;
  hostel_id?: number;
  allocated?: boolean;
}

export interface HostelReportParams extends ListParams {
  as_of?: string;
  hostel_id?: number;
  room_id?: number;
  class_section_id?: number;
}

/* ---------------------------------- forms ----------------------------------- */

const optionalText = (max: number) => z.string().trim().max(max, "too_long");

export const hostelFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  kind: z.enum(["boys", "girls", "mixed"]),
  address: optionalText(2000),
  intake: z.number().int().min(0, "invalid_number").nullable(),
  warden_staff_id: z.number().int().nullable(),
  phone: optionalText(30),
  description: optionalText(2000),
  is_active: z.boolean(),
});
export type HostelFormValues = z.infer<typeof hostelFormSchema>;

export const roomTypeFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  description: optionalText(2000),
});
export type RoomTypeFormValues = z.infer<typeof roomTypeFormSchema>;

export const roomFormSchema = z.object({
  hostel_id: z.number({ error: "required" }).int().positive("required"),
  room_type_id: z.number({ error: "required" }).int().positive("required"),
  room_no: z.string().trim().min(1, "required").max(30, "too_long"),
  floor: optionalText(30),
  beds: z
    .number({ error: "required" })
    .int("invalid_number")
    .min(1, "invalid_number")
    .max(100, "invalid_number"),
  cost_per_bed: moneySchema,
  description: optionalText(2000),
  is_active: z.boolean(),
});
export type RoomFormValues = z.infer<typeof roomFormSchema>;

export const allocateFormSchema = z.object({
  student_id: z.number({ error: "required" }).int().positive("required"),
  room_id: z.number({ error: "required" }).int().positive("required"),
  bed_label: optionalText(20),
  date: z.string(),
  note: optionalText(2000),
});
export type AllocateFormValues = z.infer<typeof allocateFormSchema>;

export const transferFormSchema = z.object({
  room_id: z.number({ error: "required" }).int().positive("required"),
  bed_label: optionalText(20),
  effective_date: z.string().min(1, "required"),
  note: optionalText(2000),
});
export type TransferFormValues = z.infer<typeof transferFormSchema>;

export const vacateFormSchema = z.object({
  vacate_date: z.string().min(1, "required"),
  note: optionalText(2000),
});
export type VacateFormValues = z.infer<typeof vacateFormSchema>;

export const feeScheduleFormSchema = z
  .object({
    periods: z.array(
      z.object({
        label: z.string().trim().min(1, "required").max(50, "too_long"),
        start_date: z.string().min(1, "required"),
        due_date: z.string().min(1, "required"),
      }),
    ),
    fine: fineRuleFormSchema,
  })
  .superRefine((value, ctx) => {
    const problem = fineError(value.fine);
    if (problem)
      ctx.addIssue({ code: "custom", path: problem.path.split("."), message: problem.message });
  });
export type FeeScheduleFormValues = z.infer<typeof feeScheduleFormSchema>;
