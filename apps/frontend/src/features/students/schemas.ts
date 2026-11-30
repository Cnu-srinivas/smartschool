import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/students/schemas.py */

export type Gender = "male" | "female" | "other";
export type BloodGroup = "A+" | "A-" | "B+" | "B-" | "AB+" | "AB-" | "O+" | "O-";
export type GuardianRelation = "father" | "mother" | "other";
export type EnrollmentStatus = "active" | "promoted" | "left" | "alumni";
export type StudentStatusFilter = "active" | "disabled" | "all";
export type PromotionAction = "promote" | "repeat" | "leave";

export const GENDERS: readonly Gender[] = ["male", "female", "other"];
export const BLOOD_GROUPS: readonly BloodGroup[] = [
  "A+",
  "A-",
  "B+",
  "B-",
  "AB+",
  "AB-",
  "O+",
  "O-",
];
export const GUARDIAN_RELATIONS: readonly GuardianRelation[] = ["father", "mother", "other"];

export interface NamedRef {
  id: number;
  name: string;
}

export interface Lookup {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  student_count: number;
}

export interface LoginInfo {
  id: number;
  username: string;
  is_active: boolean;
  last_login_at: string | null;
}

export interface ChildBrief {
  id: number;
  admission_no: string;
  full_name: string;
  is_active: boolean;
  class_section_label: string | null;
}

export interface Guardian {
  id: number;
  display_name: string;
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
  children: ChildBrief[];
  login: LoginInfo | null;
}

export interface EnrollmentInfo {
  id: number;
  academic_year_id: number;
  academic_year_name: string | null;
  class_section_id: number;
  class_id: number;
  section_id: number;
  class_section_label: string;
  roll_no: string | null;
  status: EnrollmentStatus;
  enrolled_on: string | null;
  left_on: string | null;
}

export interface Student {
  id: number;
  admission_no: string;
  admission_date: string | null;
  first_name: string;
  middle_name: string | null;
  last_name: string | null;
  full_name: string;
  gender: Gender | null;
  date_of_birth: string | null;
  blood_group: BloodGroup | null;
  religion: string | null;
  caste: string | null;
  category: NamedRef | null;
  house: NamedRef | null;
  mobile_no: string | null;
  email: string | null;
  current_address: string | null;
  permanent_address: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  photo_file_id: number | null;
  photo_url: string | null;
  national_id_no: string | null;
  local_id_no: string | null;
  is_rte: boolean;
  previous_school: string | null;
  height_cm: string | null;
  weight_kg: string | null;
  measurement_date: string | null;
  bank_account_no: string | null;
  bank_name: string | null;
  bank_ifsc: string | null;
  note: string | null;
  is_active: boolean;
  disabled_at: string | null;
  disable_reason: NamedRef | null;
  disabled_note: string | null;
  custom_fields: Record<string, unknown>;
  enrollment: EnrollmentInfo | null;
  guardian: Guardian | null;
  login: LoginInfo | null;
  created_at: string;
  updated_at: string;
}

export interface StudentListItem {
  id: number;
  admission_no: string;
  full_name: string;
  first_name: string;
  last_name: string | null;
  gender: Gender | null;
  date_of_birth: string | null;
  mobile_no: string | null;
  email: string | null;
  photo_url: string | null;
  is_active: boolean;
  disabled_at: string | null;
  disable_reason: string | null;
  category: string | null;
  house: string | null;
  guardian_name: string | null;
  guardian_phone: string | null;
  enrollment_id: number | null;
  class_section_id: number | null;
  class_section_label: string | null;
  roll_no: string | null;
}

/** Sortable: admission_no, first_name, last_name, date_of_birth, created_at, roll_no, disabled_at. */
export interface StudentListParams extends ListParams {
  status?: StudentStatusFilter;
  class_id?: number;
  section_id?: number;
  class_section_id?: number;
  category_id?: number;
  house_id?: number;
  gender?: Gender;
  guardian_id?: number;
}

export interface Credential {
  kind: "student" | "parent";
  user_id: number;
  username: string;
  password: string | null;
  created: boolean;
  emailed_to: string | null;
}

export interface StudentCreated {
  student: Student;
  credentials: Credential[];
}

export interface BulkResult {
  affected: number;
  skipped: number[];
}

export interface DocumentItem {
  id: number;
  student_id: number;
  title: string;
  file_id: number;
  original_name: string;
  content_type: string;
  size_bytes: number;
  url: string;
  created_at: string;
}

export interface TimelineItem {
  id: number;
  student_id: number;
  title: string;
  entry_date: string;
  description: string | null;
  is_visible_to_student: boolean;
  file_id: number | null;
  file_name: string | null;
  file_url: string | null;
  created_at: string;
}

export interface StudentSettings {
  auto_admission_no: boolean;
  admission_no_prefix: string;
  admission_no_digits: number;
  admission_no_next: number;
  next_admission_no_preview: string | null;
}

export interface ImportRowError {
  row: number;
  column: string | null;
  message: string;
}

export interface ImportReport {
  total_rows: number;
  valid_rows: number;
  errors: ImportRowError[];
  created: number;
  created_students: NamedRef[];
  credentials: Credential[];
  committed: boolean;
}

export interface PromotionScope {
  from_academic_year_id: number;
  from_class_section_id: number;
  to_academic_year_id: number;
  to_class_section_id: number;
}

export interface PromotionCandidate {
  student_id: number;
  admission_no: string;
  full_name: string;
  roll_no: string | null;
  enrollment_id: number;
  enrollment_status: EnrollmentStatus;
  target_enrollment: EnrollmentInfo | null;
  already_processed: boolean;
  suggested_action: PromotionAction;
}

export interface PromotionPreview {
  from_academic_year_id: number;
  to_academic_year_id: number;
  from_class_section: string;
  to_class_section: string;
  candidates: PromotionCandidate[];
}

export interface PromotionResult {
  applied: number;
  unchanged: number;
  outcomes: {
    student_id: number;
    action: PromotionAction;
    result: "applied" | "unchanged";
    new_enrollment_id: number | null;
  }[];
}

/* ------------------------------------------ forms ------------------------------------------ */

/**
 * Messages that have no key in the shared `validation` namespace yet (requested from the
 * foundation: invalid_phone, invalid_number, invalid_admission_no, date_in_past,
 * guardian_name_required). FormMessage shows non-key strings verbatim.
 */
export const MSG = {
  invalid_phone: "Enter a valid phone number.",
  invalid_number: "Enter a number with at most one decimal.",
  invalid_admission_no: "Use letters, digits, / _ . or - only.",
  date_in_past: "The date must be in the past.",
  guardian_name_required: "Enter the guardian, father or mother name.",
} as const;

const text = (max: number) => z.string().trim().max(max, "too_long");
const PHONE_RE = /^[0-9+()\-. ]{3,30}$/;
const phone = z
  .string()
  .trim()
  .refine((v) => v === "" || PHONE_RE.test(v), MSG.invalid_phone);
const email = z
  .string()
  .trim()
  .refine((v) => v === "" || z.email().safeParse(v).success, "invalid_email");
const decimal = z
  .string()
  .trim()
  .refine((v) => v === "" || /^\d{1,3}(\.\d)?$/.test(v), MSG.invalid_number);

export const guardianFormSchema = z
  .object({
    father_name: text(150),
    father_phone: phone,
    father_occupation: text(150),
    mother_name: text(150),
    mother_phone: phone,
    mother_occupation: text(150),
    guardian_is: z.enum(["father", "mother", "other"]),
    guardian_name: text(150),
    guardian_relation: text(50),
    guardian_phone: phone,
    guardian_email: email,
    guardian_occupation: text(150),
    guardian_address: text(2000),
  })
  .refine((g) => Boolean(g.guardian_name || g.father_name || g.mother_name), {
    path: ["guardian_name"],
    message: MSG.guardian_name_required,
  });
export type GuardianFormValues = z.infer<typeof guardianFormSchema>;

export const EMPTY_GUARDIAN: GuardianFormValues = {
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
};

export const profileFields = {
  admission_no: z
    .string()
    .trim()
    .refine(
      (v) => v === "" || /^[A-Za-z0-9][A-Za-z0-9/_.-]{0,49}$/.test(v),
      MSG.invalid_admission_no,
    ),
  admission_date: z.string(),
  first_name: z.string().trim().min(1, "required").max(100, "too_long"),
  middle_name: text(100),
  last_name: text(100),
  gender: z.enum(["male", "female", "other"], { error: "required" }),
  date_of_birth: z.string().min(1, "required"),
  blood_group: z.string(),
  religion: text(50),
  caste: text(50),
  category_id: z.number().int().positive().nullable(),
  house_id: z.number().int().positive().nullable(),
  mobile_no: phone,
  email,
  current_address: text(2000),
  permanent_address: text(2000),
  city: text(100),
  state: text(100),
  postal_code: text(20),
  national_id_no: text(50),
  local_id_no: text(50),
  is_rte: z.boolean(),
  previous_school: text(2000),
  height_cm: decimal,
  weight_kg: decimal,
  bank_account_no: text(50),
  bank_name: text(150),
  bank_ifsc: text(20),
  note: text(5000),
};

export const studentEditSchema = z
  .object(profileFields)
  .refine((v) => !v.date_of_birth || v.date_of_birth < new Date().toISOString().slice(0, 10), {
    path: ["date_of_birth"],
    message: MSG.date_in_past,
  })
  .refine((v) => v.admission_no !== "", { path: ["admission_no"], message: "required" });
export type StudentEditValues = z.infer<typeof studentEditSchema>;

export const studentCreateSchema = z
  .object({
    ...profileFields,
    class_section_id: z.number({ error: "required" }).int().positive("required"),
    roll_no: text(20),
    family_mode: z.enum(["new", "sibling"]),
    guardian_id: z.number().int().positive().nullable(),
    guardian: z.object(guardianFormSchema.shape),
    create_student_login: z.boolean(),
    create_parent_login: z.boolean(),
    send_credentials: z.boolean(),
    /** Not sent: whether the admission number may be left empty (auto numbering). */
    auto_admission_no: z.boolean(),
  })
  .refine((v) => !v.date_of_birth || v.date_of_birth < new Date().toISOString().slice(0, 10), {
    path: ["date_of_birth"],
    message: MSG.date_in_past,
  })
  .refine((v) => v.auto_admission_no || v.admission_no !== "", {
    path: ["admission_no"],
    message: "required",
  })
  .refine((v) => v.family_mode === "new" || v.guardian_id !== null, {
    path: ["guardian_id"],
    message: "required",
  })
  .refine(
    (v) =>
      v.family_mode === "sibling" ||
      Boolean(v.guardian.guardian_name || v.guardian.father_name || v.guardian.mother_name),
    { path: ["guardian.guardian_name"], message: MSG.guardian_name_required },
  );
export type StudentCreateValues = z.infer<typeof studentCreateSchema>;

const PROFILE_KEYS = Object.keys(profileFields) as (keyof typeof profileFields)[];

function nullIfEmpty(value: unknown): unknown {
  return value === "" ? null : value;
}

/** Form values → API body: "" becomes null; ids/bools kept. */
export function profileToBody(values: Pick<StudentEditValues, (typeof PROFILE_KEYS)[number]>) {
  const body: Record<string, unknown> = {};
  for (const key of PROFILE_KEYS) body[key] = nullIfEmpty(values[key]);
  return body;
}

export function guardianToBody(values: GuardianFormValues): Record<string, unknown> {
  return Object.fromEntries(Object.entries(values).map(([k, v]) => [k, nullIfEmpty(v)]));
}

export function studentCreateBody(values: StudentCreateValues): Record<string, unknown> {
  const body: Record<string, unknown> = {
    ...profileToBody(values),
    class_section_id: values.class_section_id,
    roll_no: nullIfEmpty(values.roll_no),
    create_student_login: values.create_student_login,
    create_parent_login: values.create_parent_login,
    send_credentials: values.send_credentials,
  };
  if (values.family_mode === "sibling") body.guardian_id = values.guardian_id;
  else body.guardian = guardianToBody(values.guardian);
  return body;
}

export function studentToEditValues(s: Student): StudentEditValues {
  return {
    admission_no: s.admission_no,
    admission_date: s.admission_date ?? "",
    first_name: s.first_name,
    middle_name: s.middle_name ?? "",
    last_name: s.last_name ?? "",
    gender: s.gender ?? "other",
    date_of_birth: s.date_of_birth ?? "",
    blood_group: s.blood_group ?? "",
    religion: s.religion ?? "",
    caste: s.caste ?? "",
    category_id: s.category?.id ?? null,
    house_id: s.house?.id ?? null,
    mobile_no: s.mobile_no ?? "",
    email: s.email ?? "",
    current_address: s.current_address ?? "",
    permanent_address: s.permanent_address ?? "",
    city: s.city ?? "",
    state: s.state ?? "",
    postal_code: s.postal_code ?? "",
    national_id_no: s.national_id_no ?? "",
    local_id_no: s.local_id_no ?? "",
    is_rte: s.is_rte,
    previous_school: s.previous_school ?? "",
    height_cm: s.height_cm ?? "",
    weight_kg: s.weight_kg ?? "",
    bank_account_no: s.bank_account_no ?? "",
    bank_name: s.bank_name ?? "",
    bank_ifsc: s.bank_ifsc ?? "",
    note: s.note ?? "",
  };
}

export function guardianToForm(g: Guardian): GuardianFormValues {
  return {
    father_name: g.father_name ?? "",
    father_phone: g.father_phone ?? "",
    father_occupation: g.father_occupation ?? "",
    mother_name: g.mother_name ?? "",
    mother_phone: g.mother_phone ?? "",
    mother_occupation: g.mother_occupation ?? "",
    guardian_is: g.guardian_is,
    guardian_name: g.guardian_name ?? "",
    guardian_relation: g.guardian_relation ?? "",
    guardian_phone: g.guardian_phone ?? "",
    guardian_email: g.guardian_email ?? "",
    guardian_occupation: g.guardian_occupation ?? "",
    guardian_address: g.guardian_address ?? "",
  };
}

export const lookupFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  description: text(1000),
  is_active: z.boolean(),
});
export type LookupFormValues = z.infer<typeof lookupFormSchema>;

export const disableFormSchema = z.object({
  disable_reason_id: z.number().int().positive().nullable(),
  note: text(2000),
});
export type DisableFormValues = z.infer<typeof disableFormSchema>;

export const timelineFormSchema = z.object({
  title: z.string().trim().min(1, "required").max(200, "too_long"),
  entry_date: z.string().min(1, "required"),
  description: text(5000),
  is_visible_to_student: z.boolean(),
});
export type TimelineFormValues = z.infer<typeof timelineFormSchema>;

export const settingsFormSchema = z.object({
  auto_admission_no: z.boolean(),
  admission_no_prefix: z
    .string()
    .trim()
    .max(20, "too_long")
    .regex(/^[A-Za-z0-9/_.-]*$/, MSG.invalid_admission_no),
  admission_no_digits: z.number().int().min(1).max(12),
  admission_no_next: z.number().int().min(1),
});
export type SettingsFormValues = z.infer<typeof settingsFormSchema>;
