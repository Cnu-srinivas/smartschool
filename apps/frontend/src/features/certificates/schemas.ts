import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* ------------------------------ Certificates -------------------------------- */
/** Mirrors apps/backend/app/modules/certificates/schemas.py. */

export type CertificatePageSize = "a4" | "a5" | "letter";
export type CertificateOrientation = "portrait" | "landscape";
export type CertificateIssueStatus = "issued" | "revoked";

export interface CertificatePlaceholder {
  key: string;
  label: string;
  sample: string;
}

export interface CertificateTemplate {
  id: number;
  name: string;
  page_size: CertificatePageSize;
  orientation: CertificateOrientation;
  header_html: string;
  body_html: string;
  footer_html: string;
  serial_prefix: string;
  show_photo: boolean;
  show_logo: boolean;
  signature_label: string | null;
  background_file_id: number | null;
  signature_file_id: number | null;
  background_url: string | null;
  signature_url: string | null;
  is_active: boolean;
  issued_count: number;
  created_at: string;
  updated_at: string;
}

/** Sortable (backend whitelist): name, created_at, id. */
export interface CertificateTemplateListParams extends ListParams {
  is_active?: boolean;
}

export interface CertificatePreview {
  header_html: string;
  body_html: string;
  footer_html: string;
  /** Full HTML document (sanitised server-side), shown in a sandboxed iframe. */
  document: string;
}

export interface CertificatePreviewInput {
  template_id?: number | null;
  page_size: CertificatePageSize;
  orientation: CertificateOrientation;
  header_html: string;
  body_html: string;
  footer_html: string;
  show_photo: boolean;
  show_logo: boolean;
  signature_label: string | null;
}

export interface CertificateIssue {
  id: number;
  template_id: number;
  template_name: string;
  student_id: number;
  student_name: string;
  admission_no: string;
  class_section: string | null;
  academic_year_id: number | null;
  serial_no: string;
  verification_code: string;
  issued_on: string;
  issued_by_id: number | null;
  issued_by_name: string | null;
  status: CertificateIssueStatus;
  revoked_at: string | null;
  revoke_reason: string | null;
  created_at: string;
}

/** Sortable (backend whitelist): serial_no, issued_on, created_at. */
export interface CertificateIssueListParams extends ListParams {
  template_id?: number;
  student_id?: number;
  status?: CertificateIssueStatus;
}

export interface CertificateGenerateInput {
  template_id: number;
  student_ids: number[];
  issued_on?: string | null;
}

/** GET /certificates/student-options. Sortable: admission_no, name, roll_no. */
export interface StudentOption {
  id: number;
  admission_no: string;
  full_name: string;
  roll_no: string | null;
  class_section_id: number;
  class_section_label: string;
  enrollment_status: "active" | "promoted" | "left" | "alumni";
  is_active: boolean;
}

export interface StudentOptionParams extends ListParams {
  class_section_id?: number;
}

/** Placeholder tokens are `{{ namespace.field }}`; only letters, digits and _ allowed. */
export function placeholderToken(key: string): string {
  return `{{ ${key} }}`;
}

export const certificateTemplateFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(150, "too_long"),
  serial_prefix: z
    .string()
    .trim()
    .min(1, "required")
    .max(20, "too_long")
    .regex(/^[A-Za-z0-9]+$/, "invalid_code"),
  page_size: z.enum(["a4", "a5", "letter"]),
  orientation: z.enum(["portrait", "landscape"]),
  header_html: z.string().max(50_000, "too_long"),
  body_html: z.string().trim().min(1, "required").max(50_000, "too_long"),
  footer_html: z.string().max(50_000, "too_long"),
  show_photo: z.boolean(),
  show_logo: z.boolean(),
  signature_label: z.string().trim().max(100, "too_long"),
  is_active: z.boolean(),
});
export type CertificateTemplateFormValues = z.infer<typeof certificateTemplateFormSchema>;

export const EMPTY_CERTIFICATE_TEMPLATE: CertificateTemplateFormValues = {
  name: "",
  serial_prefix: "",
  page_size: "a4",
  orientation: "landscape",
  header_html: "<h1>{{ school.name }}</h1>",
  body_html:
    "<p>This is to certify that <strong>{{ student.full_name }}</strong>, admission no. " +
    "{{ student.admission_no }}, is a bonafide student of {{ student.class_section }} " +
    "for the academic year {{ academic_year.name }}.</p>",
  footer_html: "<p>Date: {{ certificate.issued_on }}</p>",
  show_photo: false,
  show_logo: true,
  signature_label: "Principal",
  is_active: true,
};

export function certificateTemplateToForm(t: CertificateTemplate): CertificateTemplateFormValues {
  return {
    name: t.name,
    serial_prefix: t.serial_prefix,
    page_size: t.page_size,
    orientation: t.orientation,
    header_html: t.header_html,
    body_html: t.body_html,
    footer_html: t.footer_html,
    show_photo: t.show_photo,
    show_logo: t.show_logo,
    signature_label: t.signature_label ?? "",
    is_active: t.is_active,
  };
}

export function certificateFormToBody(values: CertificateTemplateFormValues) {
  return {
    ...values,
    serial_prefix: values.serial_prefix.toUpperCase(),
    signature_label: values.signature_label.trim() || null,
  };
}

/* --------------------------------- ID cards --------------------------------- */

export type IdCardKind = "student" | "staff";
export type IdCardLayout = "horizontal" | "vertical";

export interface IdCardField {
  key: string;
  label: string;
  sample: string;
}

export interface IdCardFields {
  student: IdCardField[];
  staff: IdCardField[];
}

export interface IdCardTemplate {
  id: number;
  kind: IdCardKind;
  name: string;
  title: string;
  layout: IdCardLayout;
  school_name: string | null;
  school_address: string | null;
  header_color: string;
  text_color: string;
  background_color: string;
  fields: string[];
  show_photo: boolean;
  show_logo: boolean;
  show_barcode: boolean;
  valid_until: string | null;
  signature_label: string | null;
  logo_file_id: number | null;
  signature_file_id: number | null;
  background_file_id: number | null;
  logo_url: string | null;
  signature_url: string | null;
  background_url: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

/** Sortable: name, created_at. */
export interface IdCardTemplateListParams extends ListParams {
  is_active?: boolean;
}

/** GET /id-cards/staff-options. Sortable: employee_id, name. */
export interface StaffCardOption {
  id: number;
  employee_id: string;
  full_name: string;
  department: string | null;
  designation: string | null;
  is_active: boolean;
}

const hexColor = z.string().regex(/^#[0-9a-fA-F]{6}$/, "invalid_code");

export const idCardTemplateFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(150, "too_long"),
  title: z.string().trim().min(1, "required").max(100, "too_long"),
  layout: z.enum(["horizontal", "vertical"]),
  school_name: z.string().trim().max(200, "too_long"),
  school_address: z.string().trim().max(500, "too_long"),
  header_color: hexColor,
  text_color: hexColor,
  background_color: hexColor,
  fields: z.array(z.string()).max(20),
  show_photo: z.boolean(),
  show_logo: z.boolean(),
  show_barcode: z.boolean(),
  valid_until: z.string().nullable(),
  signature_label: z.string().trim().max(100, "too_long"),
  is_active: z.boolean(),
});
export type IdCardTemplateFormValues = z.infer<typeof idCardTemplateFormSchema>;

export const DEFAULT_CARD_FIELDS: Record<IdCardKind, string[]> = {
  student: ["admission_no", "class_section", "father_name", "guardian_phone"],
  staff: ["employee_id", "designation", "department", "phone"],
};

export function emptyIdCardTemplate(kind: IdCardKind): IdCardTemplateFormValues {
  return {
    name: "",
    title: kind === "student" ? "Student Identity Card" : "Staff Identity Card",
    layout: "horizontal",
    school_name: "",
    school_address: "",
    header_color: "#1E3A8A",
    text_color: "#111827",
    background_color: "#FFFFFF",
    fields: DEFAULT_CARD_FIELDS[kind],
    show_photo: true,
    show_logo: true,
    show_barcode: false,
    valid_until: null,
    signature_label: "Principal",
    is_active: true,
  };
}

export function idCardTemplateToForm(t: IdCardTemplate): IdCardTemplateFormValues {
  return {
    name: t.name,
    title: t.title,
    layout: t.layout,
    school_name: t.school_name ?? "",
    school_address: t.school_address ?? "",
    header_color: t.header_color,
    text_color: t.text_color,
    background_color: t.background_color,
    fields: t.fields,
    show_photo: t.show_photo,
    show_logo: t.show_logo,
    show_barcode: t.show_barcode,
    valid_until: t.valid_until,
    signature_label: t.signature_label ?? "",
    is_active: t.is_active,
  };
}

export function idCardFormToBody(values: IdCardTemplateFormValues) {
  return {
    ...values,
    school_name: values.school_name.trim() || null,
    school_address: values.school_address.trim() || null,
    signature_label: values.signature_label.trim() || null,
    valid_until: values.valid_until || null,
  };
}
