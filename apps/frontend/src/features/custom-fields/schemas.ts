import { z } from "zod";

import { isApiError } from "@/lib/api-client";
import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/custom_fields/schemas.py */

export type CustomFieldEntity = "student" | "staff";
export type CustomFieldType =
  | "text"
  | "textarea"
  | "number"
  | "date"
  | "select"
  | "multiselect"
  | "checkbox"
  | "url"
  | "email"
  | "phone";

export const CUSTOM_FIELD_ENTITIES: readonly CustomFieldEntity[] = ["student", "staff"];
export const CUSTOM_FIELD_TYPES: readonly CustomFieldType[] = [
  "text",
  "textarea",
  "number",
  "date",
  "select",
  "multiselect",
  "checkbox",
  "url",
  "email",
  "phone",
];
export const CHOICE_TYPES: readonly CustomFieldType[] = ["select", "multiselect"];

export interface CustomFieldRules {
  min_length?: number;
  max_length?: number;
  min_value?: number;
  max_value?: number;
  pattern?: string;
}

/** CustomFieldRead / CustomFieldListItem */
export interface CustomFieldDefinition {
  id: number;
  entity: CustomFieldEntity;
  key: string;
  label: string;
  field_type: CustomFieldType;
  options: string[];
  is_required: boolean;
  validation: CustomFieldRules;
  help_text: string | null;
  visible_on_table: boolean;
  visible_on_portal: boolean;
  sort_order: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  usage_count?: number;
}

/** Sortable: sort_order, label, key, entity, created_at. */
export interface CustomFieldListParams extends ListParams {
  entity?: CustomFieldEntity;
  is_active?: boolean;
}

export type CustomValues = Record<string, unknown>;

/** CustomFieldSystemFieldRead */
export interface SystemField {
  entity: CustomFieldEntity;
  key: string;
  group: string;
  is_enabled: boolean;
  is_required: boolean;
  can_require: boolean;
}

export interface SystemFields {
  entity: CustomFieldEntity;
  fields: SystemField[];
}

/* --- Student profile update -------------------------------------------------------------- */

export type ProfileRequestStatus = "pending" | "approved" | "rejected" | "cancelled";

export interface ProfileEditableField {
  key: string;
  target: "student" | "guardian" | "custom";
  group: string;
  label: string | null;
  available: boolean;
}

export interface ProfileUpdateSettings {
  student_enabled: boolean;
  parent_enabled: boolean;
  requires_approval: boolean;
  student_fields: string[];
  parent_fields: string[];
  available_fields: ProfileEditableField[];
  updated_at: string | null;
}

export type ProfileUpdateSettingsBody = Partial<
  Pick<
    ProfileUpdateSettings,
    "student_enabled" | "parent_enabled" | "requires_approval" | "student_fields" | "parent_fields"
  >
>;

export interface ProfileRequest {
  id: number;
  student_id: number;
  student_name: string;
  admission_no: string;
  class_section_label: string | null;
  requested_by_user_id: number;
  requested_by: string;
  requester_type: "student" | "parent";
  status: ProfileRequestStatus;
  changes: Record<string, { from: unknown; to: unknown }>;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  created_at: string;
}

export interface ProfileRequestListParams extends ListParams {
  status?: ProfileRequestStatus;
  student_id?: number;
}

export interface PortalEditableField {
  key: string;
  target: "student" | "guardian" | "custom";
  group: string;
  label: string | null;
  field_type: CustomFieldType | null;
  options: string[];
  is_required: boolean;
  value: unknown;
}

export interface PortalCustomValue {
  key: string;
  label: string;
  field_type: CustomFieldType;
  value: unknown;
}

export interface PortalProfileUpdateInfo {
  can_edit: boolean;
  requires_approval: boolean;
  fields: PortalEditableField[];
  pending_request: ProfileRequest | null;
  last_request: ProfileRequest | null;
  custom_fields: PortalCustomValue[];
}

export interface PortalProfileUpdateResult {
  status: "applied" | "pending";
  request: ProfileRequest | null;
}

export const CUSTOM_PREFIX = "custom:";

/** Built-in editable fields: how the portal form renders them (default: text). */
export const PROFILE_FIELD_INPUTS: Record<
  string,
  "text" | "textarea" | "date" | "select" | "tel" | "email" | "decimal"
> = {
  date_of_birth: "date",
  gender: "select",
  blood_group: "select",
  mobile_no: "tel",
  father_phone: "tel",
  mother_phone: "tel",
  guardian_phone: "tel",
  email: "email",
  guardian_email: "email",
  current_address: "textarea",
  permanent_address: "textarea",
  guardian_address: "textarea",
  previous_school: "textarea",
  height_cm: "decimal",
  weight_kg: "decimal",
};

/* --- Definition form --------------------------------------------------------------------- */

const KEY_RE = /^[a-z][a-z0-9_]{0,63}$/;
/** No key in the shared `validation` namespace yet (requested); shown verbatim. */
export const MSG_INVALID_KEY = "Use lowercase letters, digits and _ (starting with a letter).";
const optionalInt = z
  .string()
  .trim()
  .refine((v) => v === "" || /^\d+$/.test(v), "invalid_number");
const optionalNumber = z
  .string()
  .trim()
  .refine((v) => v === "" || Number.isFinite(Number(v)), "invalid_number");

export const customFieldFormSchema = z
  .object({
    entity: z.enum(["student", "staff"]),
    key: z
      .string()
      .trim()
      .refine((v) => v === "" || KEY_RE.test(v), MSG_INVALID_KEY),
    label: z.string().trim().min(1, "required").max(150, "too_long"),
    field_type: z.enum([
      "text",
      "textarea",
      "number",
      "date",
      "select",
      "multiselect",
      "checkbox",
      "url",
      "email",
      "phone",
    ]),
    /** One option per line. */
    options: z.string().max(10000, "too_long"),
    is_required: z.boolean(),
    min_length: optionalInt,
    max_length: optionalInt,
    min_value: optionalNumber,
    max_value: optionalNumber,
    pattern: z.string().max(200, "too_long"),
    help_text: z.string().trim().max(255, "too_long"),
    visible_on_table: z.boolean(),
    visible_on_portal: z.boolean(),
    sort_order: z.number().int().min(0).max(10000).nullable(),
    is_active: z.boolean(),
  })
  .refine((v) => !CHOICE_TYPES.includes(v.field_type) || splitOptions(v.options).length > 0, {
    path: ["options"],
    message: "required",
  });
export type CustomFieldFormValues = z.infer<typeof customFieldFormSchema>;

export const EMPTY_CUSTOM_FIELD: CustomFieldFormValues = {
  entity: "student",
  key: "",
  label: "",
  field_type: "text",
  options: "",
  is_required: false,
  min_length: "",
  max_length: "",
  min_value: "",
  max_value: "",
  pattern: "",
  help_text: "",
  visible_on_table: false,
  visible_on_portal: false,
  sort_order: 0,
  is_active: true,
};

export function splitOptions(text: string): string[] {
  return text
    .split("\n")
    .map((o) => o.trim())
    .filter(Boolean);
}

export function definitionToForm(d: CustomFieldDefinition): CustomFieldFormValues {
  const rule = (v: number | undefined) => (v === undefined || v === null ? "" : String(v));
  return {
    entity: d.entity,
    key: d.key,
    label: d.label,
    field_type: d.field_type,
    options: d.options.join("\n"),
    is_required: d.is_required,
    min_length: rule(d.validation.min_length),
    max_length: rule(d.validation.max_length),
    min_value: rule(d.validation.min_value),
    max_value: rule(d.validation.max_value),
    pattern: d.validation.pattern ?? "",
    help_text: d.help_text ?? "",
    visible_on_table: d.visible_on_table,
    visible_on_portal: d.visible_on_portal,
    sort_order: d.sort_order,
    is_active: d.is_active,
  };
}

/** Form values -> API body. ``entity``, ``key`` and ``field_type`` are sent on create only. */
export function definitionBody(v: CustomFieldFormValues, isEdit: boolean): Record<string, unknown> {
  const num = (s: string) => (s.trim() === "" ? undefined : Number(s));
  const validation: CustomFieldRules = {};
  if (v.field_type === "text" || v.field_type === "textarea") {
    validation.min_length = num(v.min_length);
    validation.max_length = num(v.max_length);
    if (v.field_type === "text" && v.pattern.trim()) validation.pattern = v.pattern.trim();
  }
  if (v.field_type === "number") {
    validation.min_value = num(v.min_value);
    validation.max_value = num(v.max_value);
  }
  const body: Record<string, unknown> = {
    label: v.label,
    options: CHOICE_TYPES.includes(v.field_type) ? splitOptions(v.options) : [],
    is_required: v.is_required,
    validation: Object.fromEntries(Object.entries(validation).filter(([, x]) => x !== undefined)),
    help_text: v.help_text || null,
    visible_on_table: v.visible_on_table,
    visible_on_portal: v.visible_on_portal,
    sort_order: v.sort_order ?? 0,
    is_active: v.is_active,
  };
  if (!isEdit) {
    body.entity = v.entity;
    body.field_type = v.field_type;
    if (v.key) body.key = v.key;
  }
  return body;
}

/* --- Values ------------------------------------------------------------------------------ */

export function isEmptyValue(value: unknown): boolean {
  return (
    value === null ||
    value === undefined ||
    value === "" ||
    (Array.isArray(value) && value.length === 0)
  );
}

/** Plain-text rendering of a stored value (dates stay ISO; use DateText for display). */
export function formatCustomValue(value: unknown, yes: string, no: string): string {
  if (isEmptyValue(value)) return "";
  if (typeof value === "boolean") return value ? yes : no;
  if (Array.isArray(value)) return value.map(String).join(", ");
  if (typeof value === "object") return JSON.stringify(value);
  return String(value as string | number);
}

/** `custom_fields.<key>` errors of a 422 (to show next to the dynamic inputs). */
export function customFieldErrors(
  error: unknown,
  prefix = "custom_fields.",
): Record<string, string> {
  if (!isApiError(error)) return {};
  const out: Record<string, string> = {};
  for (const [field, message] of Object.entries(error.fieldErrors)) {
    if (field.startsWith(prefix)) out[field.slice(prefix.length)] = message;
  }
  return out;
}

/** Values to send: the stored dict with the edited keys replaced (undeclared keys are kept). */
export function mergeCustomValues(stored: CustomValues, edited: CustomValues): CustomValues {
  const out: CustomValues = { ...stored };
  for (const [key, value] of Object.entries(edited)) {
    if (isEmptyValue(value)) out[key] = null;
    else out[key] = value;
  }
  return out;
}
