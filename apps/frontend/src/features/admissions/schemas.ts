import { z } from "zod";

import type { ListParams } from "@/lib/api-types";
import type {
  BloodGroup,
  Credential,
  Gender,
  GuardianRelation,
  NamedRef,
} from "@/features/students/schemas";

/* Mirrors apps/backend/app/modules/admissions/schemas.py */

export type AdmissionStatus = "submitted" | "approved" | "rejected";
export type FieldMode = "hidden" | "optional" | "required";

export const CONFIGURABLE_FIELDS = [
  "middle_name",
  "last_name",
  "blood_group",
  "religion",
  "caste",
  "category_id",
  "mobile_no",
  "email",
  "current_address",
  "permanent_address",
  "city",
  "state",
  "postal_code",
  "national_id_no",
  "previous_school",
  "note",
  "father_name",
  "father_phone",
  "father_occupation",
  "mother_name",
  "mother_phone",
  "mother_occupation",
  "guardian_name",
  "guardian_relation",
  "guardian_phone",
  "guardian_email",
  "guardian_occupation",
  "guardian_address",
  "photo",
  "documents",
] as const;
export type ConfigurableField = (typeof CONFIGURABLE_FIELDS)[number];

export interface PublicForm {
  is_open: boolean;
  academic_year: NamedRef | null;
  instructions: string | null;
  terms: string | null;
  fields: Record<ConfigurableField, FieldMode>;
  class_sections: NamedRef[];
  categories: NamedRef[];
  max_documents: number;
}

export interface SubmitResult {
  reference_no: string;
  status: AdmissionStatus;
  submitted_at: string;
}

export interface PublicStatus {
  reference_no: string;
  status: AdmissionStatus;
  applicant_name: string;
  class_section: string;
  submitted_at: string;
  reviewed_at: string | null;
  rejection_reason: string | null;
  admission_no: string | null;
}

export interface AdmissionDocument {
  id: number;
  title: string;
  file_id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
  url: string;
}

export interface AdmissionListItem {
  id: number;
  reference_no: string;
  status: AdmissionStatus;
  full_name: string;
  gender: Gender;
  date_of_birth: string;
  class_section_id: number;
  class_section_label: string;
  guardian_name: string | null;
  guardian_phone: string | null;
  email: string | null;
  submitted_at: string;
  student_id: number | null;
}

export interface Admission {
  id: number;
  reference_no: string;
  status: AdmissionStatus;
  academic_year: NamedRef;
  class_section: NamedRef;
  first_name: string;
  middle_name: string | null;
  last_name: string | null;
  full_name: string;
  gender: Gender;
  date_of_birth: string;
  blood_group: BloodGroup | null;
  religion: string | null;
  caste: string | null;
  category: NamedRef | null;
  mobile_no: string | null;
  email: string | null;
  current_address: string | null;
  permanent_address: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  national_id_no: string | null;
  previous_school: string | null;
  note: string | null;
  father_name: string | null;
  father_phone: string | null;
  father_occupation: string | null;
  mother_name: string | null;
  mother_phone: string | null;
  mother_occupation: string | null;
  guardian_is: GuardianRelation;
  guardian_name: string | null;
  guardian_relation: string | null;
  guardian_phone: string | null;
  guardian_email: string | null;
  guardian_occupation: string | null;
  guardian_address: string | null;
  photo_url: string | null;
  documents: AdmissionDocument[];
  submitted_at: string;
  submitted_ip: string | null;
  reviewed_at: string | null;
  reviewed_by: string | null;
  rejection_reason: string | null;
  student_id: number | null;
}

export interface AdmissionListParams extends ListParams {
  status?: AdmissionStatus;
  class_section_id?: number;
}

export interface ApproveResult {
  admission: Admission;
  student_id: number;
  credentials: Credential[];
}

export interface AdmissionSettings {
  is_open: boolean;
  academic_year_id: number | null;
  instructions: string | null;
  terms: string | null;
  fields: Record<ConfigurableField, FieldMode>;
  class_section_ids: number[];
  max_documents: number;
}

/* ------------------------------------------ forms ------------------------------------------ */

const PHONE_RE = /^[0-9+()\-. ]{3,30}$/;
const opt = (max: number) => z.string().trim().max(max, "too_long");

/** Public application form; `fields` config decides which optional values are required. */
export function buildApplicationSchema(fields: Partial<Record<ConfigurableField, FieldMode>>) {
  const base = z.object({
    class_section_id: z.number({ error: "required" }).int().positive("required"),
    first_name: z.string().trim().min(1, "required").max(100, "too_long"),
    middle_name: opt(100),
    last_name: opt(100),
    gender: z.enum(["male", "female", "other"], { error: "required" }),
    date_of_birth: z.string().min(1, "required"),
    blood_group: z.string(),
    religion: opt(50),
    caste: opt(50),
    category_id: z.number().int().positive().nullable(),
    mobile_no: opt(30),
    email: opt(255),
    current_address: opt(2000),
    permanent_address: opt(2000),
    city: opt(100),
    state: opt(100),
    postal_code: opt(20),
    national_id_no: opt(50),
    previous_school: opt(2000),
    note: opt(2000),
    father_name: opt(150),
    father_phone: opt(30),
    father_occupation: opt(150),
    mother_name: opt(150),
    mother_phone: opt(30),
    mother_occupation: opt(150),
    guardian_is: z.enum(["father", "mother", "other"]),
    guardian_name: opt(150),
    guardian_relation: opt(50),
    guardian_phone: opt(30),
    guardian_email: opt(255),
    guardian_occupation: opt(150),
    guardian_address: opt(2000),
    accept_terms: z.boolean(),
    website: z.string(),
  });
  return base.superRefine((v, ctx) => {
    const today = new Date().toISOString().slice(0, 10);
    if (v.date_of_birth && v.date_of_birth >= today)
      ctx.addIssue({
        code: "custom",
        path: ["date_of_birth"],
        message: "Date of birth must be in the past.",
      });
    if (!v.accept_terms)
      ctx.addIssue({ code: "custom", path: ["accept_terms"], message: "required" });
    for (const key of ["mobile_no", "father_phone", "mother_phone", "guardian_phone"] as const) {
      if (v[key] && !PHONE_RE.test(v[key]))
        ctx.addIssue({ code: "custom", path: [key], message: "Enter a valid phone number." });
    }
    for (const key of ["email", "guardian_email"] as const) {
      if (v[key] && !z.email().safeParse(v[key]).success)
        ctx.addIssue({ code: "custom", path: [key], message: "invalid_email" });
    }
    for (const [key, mode] of Object.entries(fields)) {
      if (mode !== "required" || key === "photo" || key === "documents") continue;
      const value = (v as Record<string, unknown>)[key];
      if (value === "" || value === null || value === undefined)
        ctx.addIssue({ code: "custom", path: [key], message: "required" });
    }
    if (!v.guardian_name && !v.father_name && !v.mother_name)
      ctx.addIssue({
        code: "custom",
        path: ["guardian_name"],
        message: "Enter a parent or guardian name.",
      });
  });
}
export type ApplicationValues = z.infer<ReturnType<typeof buildApplicationSchema>>;

export const EMPTY_APPLICATION: ApplicationValues = {
  class_section_id: undefined as unknown as number,
  first_name: "",
  middle_name: "",
  last_name: "",
  gender: undefined as unknown as Gender,
  date_of_birth: "",
  blood_group: "",
  religion: "",
  caste: "",
  category_id: null,
  mobile_no: "",
  email: "",
  current_address: "",
  permanent_address: "",
  city: "",
  state: "",
  postal_code: "",
  national_id_no: "",
  previous_school: "",
  note: "",
  father_name: "",
  father_phone: "",
  father_occupation: "",
  mother_name: "",
  mother_phone: "",
  mother_occupation: "",
  guardian_is: "father",
  guardian_name: "",
  guardian_relation: "",
  guardian_phone: "",
  guardian_email: "",
  guardian_occupation: "",
  guardian_address: "",
  accept_terms: false,
  website: "",
};

/** Blank strings become null for the API. */
export function applicationBody(values: ApplicationValues): Record<string, unknown> {
  return Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v === "" ? null : v]));
}

export const statusCheckSchema = z.object({
  reference_no: z.string().trim().min(4, "required").max(20, "too_long"),
  date_of_birth: z.string().min(1, "required"),
});
export type StatusCheckValues = z.infer<typeof statusCheckSchema>;

export const approveSchema = z.object({
  admission_no: z.string().trim().max(50, "too_long"),
  roll_no: z.string().trim().max(20, "too_long"),
  class_section_id: z.number().int().positive().nullable(),
  create_student_login: z.boolean(),
  create_parent_login: z.boolean(),
  send_credentials: z.boolean(),
});
export type ApproveValues = z.infer<typeof approveSchema>;

export const rejectSchema = z.object({
  reason: z.string().trim().min(3, "min_2").max(2000, "too_long"),
});
export type RejectValues = z.infer<typeof rejectSchema>;

export const settingsSchema = z.object({
  is_open: z.boolean(),
  instructions: z.string().max(10000, "too_long"),
  terms: z.string().max(10000, "too_long"),
  max_documents: z.number().int().min(0).max(10),
  class_section_ids: z.array(z.number().int().positive()),
  fields: z.record(z.string(), z.enum(["hidden", "optional", "required"])),
});
export type SettingsValues = z.infer<typeof settingsSchema>;
