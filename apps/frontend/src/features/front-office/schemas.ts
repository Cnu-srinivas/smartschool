import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/front_office/schemas.py (field for field, snake_case). */

export type LookupKind = "visitor-purposes" | "complaint-types" | "sources" | "references";
export type EnquiryStatus = "active" | "passive" | "won" | "lost" | "dead";
export type MeetingWith = "staff" | "student" | "other";
export type CallType = "incoming" | "outgoing";
export type PostalKind = "dispatch" | "receive";
export type ComplaintStatus = "open" | "in_progress" | "resolved" | "closed";
export type AdmissionStatus = "submitted" | "approved" | "rejected";

export const ENQUIRY_STATUSES: readonly EnquiryStatus[] = [
  "active",
  "passive",
  "won",
  "lost",
  "dead",
];
export const COMPLAINT_STATUSES: readonly ComplaintStatus[] = [
  "open",
  "in_progress",
  "resolved",
  "closed",
];
export const LOOKUP_KINDS: readonly LookupKind[] = [
  "visitor-purposes",
  "complaint-types",
  "sources",
  "references",
];

export interface NamedRef {
  id: number;
  name: string;
}

export interface StudentRef {
  id: number;
  full_name: string;
  admission_no: string;
  class_section_label: string | null;
}

export interface FileMeta {
  id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
}

/** FrontOfficeLookupRead */
export interface Lookup {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  usage_count: number;
}

export interface StaffOption {
  id: number;
  employee_id: string;
  full_name: string;
}
export interface ClassOption {
  id: number;
  name: string;
}
export interface ClassSectionOption {
  id: number;
  class_id: number;
  label: string;
}
export type StudentOption = StudentRef;

/* --------------------------------- Enquiries --------------------------------- */

export interface AdmissionLink {
  id: number;
  reference_no: string;
  status: AdmissionStatus;
  student_id: number | null;
}

/** FrontOfficeEnquiryRead */
export interface Enquiry {
  id: number;
  name: string;
  phone: string;
  email: string | null;
  address: string | null;
  description: string | null;
  note: string | null;
  enquiry_date: string;
  next_follow_up_date: string | null;
  school_class: NamedRef | null;
  source: NamedRef | null;
  reference: NamedRef | null;
  assigned_staff: NamedRef | null;
  no_of_children: number;
  status: EnquiryStatus;
  is_overdue: boolean;
  follow_up_count: number;
  last_follow_up_date: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
  admission: AdmissionLink | null;
  converted_at: string | null;
}

/** Sortable: enquiry_date, name, next_follow_up_date, status, created_at. */
export interface EnquiryListParams extends ListParams {
  status?: EnquiryStatus;
  class_id?: number;
  source_id?: number;
  reference_id?: number;
  assigned_staff_id?: number;
  date_from?: string;
  date_to?: string;
  follow_up_due?: boolean;
  phone?: string;
}

export interface EnquiryStats {
  date_from: string;
  date_to: string;
  total: number;
  by_status: Record<EnquiryStatus, number>;
  follow_ups_due: number;
}

/** FrontOfficeFollowUpRead */
export interface FollowUp {
  id: number;
  enquiry_id: number;
  follow_up_date: string;
  next_follow_up_date: string | null;
  response: string;
  note: string | null;
  created_by: string | null;
  created_at: string;
}

/* --------------------------------- Registers --------------------------------- */

/** FrontOfficeVisitorRead */
export interface Visitor {
  id: number;
  purpose: NamedRef | null;
  name: string;
  phone: string | null;
  email: string | null;
  id_proof: string | null;
  id_proof_file: FileMeta | null;
  number_of_persons: number;
  visit_date: string;
  check_in_time: string | null;
  check_out_time: string | null;
  meeting_with: MeetingWith;
  staff: NamedRef | null;
  student: StudentRef | null;
  note: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface VisitorListParams extends ListParams {
  date_from?: string;
  date_to?: string;
  purpose_id?: number;
  meeting_with?: MeetingWith;
  checked_out?: boolean;
}

/** FrontOfficePhoneCallRead */
export interface PhoneCall {
  id: number;
  call_type: CallType;
  name: string | null;
  phone: string;
  call_date: string;
  follow_up_date: string | null;
  duration_minutes: number | null;
  description: string | null;
  note: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface PhoneCallListParams extends ListParams {
  call_type?: CallType;
  date_from?: string;
  date_to?: string;
  follow_up_due?: boolean;
}

/** FrontOfficePostalRead */
export interface PostalRecord {
  id: number;
  kind: PostalKind;
  reference_no: string | null;
  to_title: string | null;
  from_title: string | null;
  address: string | null;
  note: string | null;
  postal_date: string;
  attachment: FileMeta | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface DateRangeParams extends ListParams {
  date_from?: string;
  date_to?: string;
}

/** FrontOfficeComplaintRead */
export interface Complaint {
  id: number;
  complaint_type: NamedRef | null;
  source: NamedRef | null;
  complainant_name: string;
  phone: string | null;
  email: string | null;
  complaint_date: string;
  description: string | null;
  assigned_staff: NamedRef | null;
  action_taken: string | null;
  note: string | null;
  status: ComplaintStatus;
  resolved_on: string | null;
  attachment: FileMeta | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface ComplaintListParams extends ListParams {
  status?: ComplaintStatus;
  complaint_type_id?: number;
  source_id?: number;
  assigned_staff_id?: number;
  date_from?: string;
  date_to?: string;
}

/* ----------------------------------- Forms ----------------------------------- */
// Messages are i18n keys of the shared `validation` namespace.

const PHONE_RE = /^[0-9+()\-. ]{3,30}$/;
const text = (max: number) => z.string().trim().max(max, "too_long");
const requiredText = (max: number) => z.string().trim().min(1, "required").max(max, "too_long");
const phone = z.string().trim().regex(PHONE_RE, "invalid_phone");
const optionalPhone = z.union([z.literal(""), phone]);
const optionalEmail = z.union([z.literal(""), z.string().trim().email("invalid_email")]);
const requiredDate = z.string({ message: "required" }).min(1, "required");
const optionalDate = z.string().nullable();
const optionalId = z.number().int().positive().nullable();
const optionalTime = z.union([z.literal(""), z.string().regex(/^\d{2}:\d{2}(:\d{2})?$/)]);

function notBefore(start: string | null | undefined, end: string | null | undefined) {
  return !start || !end || end >= start;
}

export const lookupFormSchema = z.object({
  name: requiredText(100),
  description: text(2000),
  is_active: z.boolean(),
});
export type LookupFormValues = z.infer<typeof lookupFormSchema>;

export const enquiryFormSchema = z
  .object({
    name: requiredText(150),
    phone,
    email: optionalEmail,
    address: text(2000),
    description: text(5000),
    note: text(5000),
    enquiry_date: requiredDate,
    next_follow_up_date: optionalDate,
    class_id: optionalId,
    source_id: optionalId,
    reference_id: optionalId,
    assigned_staff_id: optionalId,
    no_of_children: z.number({ message: "invalid_number" }).int().min(1).max(20),
  })
  .refine((v) => notBefore(v.enquiry_date, v.next_follow_up_date), {
    path: ["next_follow_up_date"],
    message: "end_before_start",
  });
export type EnquiryFormValues = z.infer<typeof enquiryFormSchema>;

export const followUpFormSchema = z
  .object({
    follow_up_date: requiredDate,
    next_follow_up_date: optionalDate,
    response: requiredText(5000),
    note: text(5000),
    status: z.enum(["", "active", "passive", "won", "lost", "dead"]),
  })
  .refine((v) => notBefore(v.follow_up_date, v.next_follow_up_date), {
    path: ["next_follow_up_date"],
    message: "end_before_start",
  });
export type FollowUpFormValues = z.infer<typeof followUpFormSchema>;

/** POST /front-office/enquiries/{id}/convert (admissions ApplicationFields, the essentials). */
export const convertFormSchema = z
  .object({
    class_section_id: z.number({ message: "required" }).int().positive("required"),
    first_name: requiredText(100),
    last_name: text(100),
    gender: z.enum(["male", "female", "other"], { message: "required" }),
    date_of_birth: requiredDate,
    guardian_is: z.enum(["father", "mother", "other"]),
    guardian_name: requiredText(150),
    guardian_relation: text(50),
    guardian_phone: optionalPhone,
    guardian_email: optionalEmail,
    guardian_address: text(2000),
    previous_school: text(2000),
  })
  .refine((v) => !v.date_of_birth || v.date_of_birth < new Date().toISOString().slice(0, 10), {
    path: ["date_of_birth"],
    message: "date_in_past",
  });
export type ConvertFormValues = z.infer<typeof convertFormSchema>;

export const visitorFormSchema = z
  .object({
    purpose_id: optionalId,
    name: requiredText(150),
    phone: optionalPhone,
    email: optionalEmail,
    id_proof: text(100),
    number_of_persons: z.number({ message: "invalid_number" }).int().min(1).max(500),
    visit_date: requiredDate,
    check_in_time: optionalTime,
    check_out_time: optionalTime,
    meeting_with: z.enum(["staff", "student", "other"]),
    staff_id: optionalId,
    student_id: optionalId,
    note: text(5000),
  })
  .refine((v) => v.meeting_with !== "staff" || v.staff_id !== null, {
    path: ["staff_id"],
    message: "required",
  })
  .refine((v) => v.meeting_with !== "student" || v.student_id !== null, {
    path: ["student_id"],
    message: "required",
  })
  .refine((v) => !v.check_in_time || !v.check_out_time || v.check_out_time >= v.check_in_time, {
    path: ["check_out_time"],
    message: "end_before_start",
  });
export type VisitorFormValues = z.infer<typeof visitorFormSchema>;

export const phoneCallFormSchema = z
  .object({
    call_type: z.enum(["incoming", "outgoing"]),
    name: text(150),
    phone,
    call_date: requiredDate,
    follow_up_date: optionalDate,
    duration_minutes: z.number({ message: "invalid_number" }).int().min(0).max(1440).nullable(),
    description: text(5000),
    note: text(5000),
  })
  .refine((v) => notBefore(v.call_date, v.follow_up_date), {
    path: ["follow_up_date"],
    message: "end_before_start",
  });
export type PhoneCallFormValues = z.infer<typeof phoneCallFormSchema>;

export function postalFormSchema(kind: PostalKind) {
  const party = kind === "dispatch" ? "to_title" : "from_title";
  return z
    .object({
      reference_no: text(50),
      to_title: text(150),
      from_title: text(150),
      address: text(2000),
      note: text(5000),
      postal_date: requiredDate,
    })
    .refine((v) => v[party].length > 0, { path: [party], message: "required" });
}
export type PostalFormValues = z.infer<ReturnType<typeof postalFormSchema>>;

export const complaintFormSchema = z
  .object({
    complaint_type_id: optionalId,
    source_id: optionalId,
    complainant_name: requiredText(150),
    phone: optionalPhone,
    email: optionalEmail,
    complaint_date: requiredDate,
    description: text(5000),
    assigned_staff_id: optionalId,
    action_taken: text(5000),
    note: text(5000),
    status: z.enum(["open", "in_progress", "resolved", "closed"]),
    resolved_on: optionalDate,
  })
  .refine((v) => notBefore(v.complaint_date, v.resolved_on), {
    path: ["resolved_on"],
    message: "end_before_start",
  });
export type ComplaintFormValues = z.infer<typeof complaintFormSchema>;

/** Form strings → API body: "" becomes null (the backend treats "" the same way). */
export function blankToNull<T extends Record<string, unknown>>(values: T): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(values).map(([key, value]) => [key, value === "" ? null : value]),
  );
}
