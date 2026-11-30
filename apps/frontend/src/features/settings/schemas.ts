import { z } from "zod";

import type { ModuleKey, PortalFeatureKey } from "@/config/resources";

/* Mirrors apps/backend/app/modules/settings/schemas.py */

export const attendanceModes = ["daily", "period"] as const;
export type AttendanceMode = (typeof attendanceModes)[number];
export const currencyPositions = ["before", "after"] as const;
export type CurrencyPosition = (typeof currencyPositions)[number];

/** Backend date formats (moment-style tokens). Convert with `toDateFnsPattern`. */
export const DATE_FORMATS = [
  "YYYY-MM-DD",
  "DD-MM-YYYY",
  "MM-DD-YYYY",
  "DD/MM/YYYY",
  "MM/DD/YYYY",
  "YYYY/MM/DD",
  "DD.MM.YYYY",
  "DD MMM YYYY",
] as const;
export type DateFormat = (typeof DATE_FORMATS)[number];

export function toDateFnsPattern(format: string): string {
  return format.replace(/YYYY/g, "yyyy").replace(/DD/g, "dd");
}

export const COMMON_CURRENCIES = [
  "USD",
  "EUR",
  "GBP",
  "INR",
  "AED",
  "SAR",
  "NGN",
  "KES",
  "PKR",
  "BDT",
  "ZAR",
  "AUD",
  "CAD",
] as const;

/** 0 = Monday … 6 = Sunday (Python weekday numbering). */
export const WEEK_DAYS = [0, 1, 2, 3, 4, 5, 6] as const;

export type ModuleToggles = Partial<Record<ModuleKey, boolean>>;
export type PortalToggles = Partial<Record<PortalFeatureKey, boolean>>;

/** GET/PUT /settings (general_setting:view / general_setting:edit). */
export interface SchoolSettings {
  name: string;
  code: string | null;
  address: string | null;
  phone: string | null;
  email: string | null;
  website: string | null;
  logo_file_id: number | null;
  logo_url: string | null;
  currency_code: string;
  currency_symbol: string;
  currency_position: CurrencyPosition;
  timezone: string;
  date_format: string;
  locale: string;
  is_rtl: boolean;
  start_month: number;
  week_start_day: number;
  current_academic_year: { id: number; name: string } | null;
  attendance_mode: AttendanceMode;
  modules: ModuleToggles;
  student_portal: PortalToggles;
  parent_portal: PortalToggles;
  student_panel_login: boolean;
  parent_panel_login: boolean;
  maintenance_mode: boolean;
  extra: Record<string, unknown>;
  updated_at: string;
}

/**
 * GET /settings/public (no auth): branding, formatting and the non-sensitive feature
 * flags every signed-in user needs (module toggles, attendance mode, portal features).
 */
export interface PublicSettings {
  name: string;
  logo_url: string | null;
  locale: string;
  is_rtl: boolean;
  timezone: string;
  date_format: string;
  currency_code: string;
  currency_symbol: string;
  currency_position: CurrencyPosition;
  student_panel_login: boolean;
  parent_panel_login: boolean;
  maintenance_mode: boolean;
  /** 0 = Monday … 6 = Sunday. */
  week_start_day: number;
  attendance_mode: AttendanceMode;
  modules: ModuleToggles;
  student_portal: PortalToggles;
  parent_portal: PortalToggles;
}

/** GET /settings/modules (module_setting:view). */
export interface ModuleSettings {
  modules: ModuleToggles;
  student_portal: PortalToggles;
  parent_portal: PortalToggles;
  updated_at: string;
}

/* --------------------------------- Form schema -------------------------------- */

const optionalText = (max: number) => z.string().trim().max(max, "too_long");

export const settingsFormSchema = z.object({
  name: z.string().trim().min(2, "min_2").max(200, "too_long"),
  code: optionalText(50),
  address: optionalText(2000),
  phone: optionalText(50),
  email: z.union([z.literal(""), z.email("invalid_email")]),
  website: optionalText(255),
  currency_code: z
    .string()
    .trim()
    .regex(/^[A-Za-z]{3}$/, "currency_code"),
  currency_symbol: z.string().trim().min(1, "required").max(8, "too_long"),
  currency_position: z.enum(currencyPositions),
  timezone: z.string().min(1, "required"),
  date_format: z.enum(DATE_FORMATS),
  locale: z.string().regex(/^[a-z]{2,3}(-[A-Za-z]{2,4})?$/, "invalid_locale"),
  is_rtl: z.boolean(),
  start_month: z.number().int().min(1).max(12),
  week_start_day: z.number().int().min(0).max(6),
  attendance_mode: z.enum(attendanceModes),
  student_panel_login: z.boolean(),
  parent_panel_login: z.boolean(),
  maintenance_mode: z.boolean(),
});
export type SettingsFormValues = z.infer<typeof settingsFormSchema>;

/** PUT /settings body: every field optional; unknown fields are rejected by the API. */
export type SettingsUpdate = Partial<
  Omit<SettingsFormValues, "code" | "address" | "phone" | "email" | "website"> & {
    code: string | null;
    address: string | null;
    phone: string | null;
    email: string | null;
    website: string | null;
    logo_file_id: number | null;
    current_academic_year_id: number | null;
  }
>;

/** PUT /settings/modules body (module_setting:edit). */
export interface ModulesUpdate {
  modules?: ModuleToggles;
  student_portal?: PortalToggles;
  parent_portal?: PortalToggles;
}

export function settingsToForm(settings: SchoolSettings): SettingsFormValues {
  const dateFormat = (DATE_FORMATS as readonly string[]).includes(settings.date_format)
    ? (settings.date_format as DateFormat)
    : "DD/MM/YYYY";
  return {
    name: settings.name,
    code: settings.code ?? "",
    address: settings.address ?? "",
    phone: settings.phone ?? "",
    email: settings.email ?? "",
    website: settings.website ?? "",
    currency_code: settings.currency_code,
    currency_symbol: settings.currency_symbol,
    currency_position: settings.currency_position,
    timezone: settings.timezone,
    date_format: dateFormat,
    locale: settings.locale,
    is_rtl: settings.is_rtl,
    start_month: settings.start_month,
    week_start_day: settings.week_start_day,
    attendance_mode: settings.attendance_mode,
    student_panel_login: settings.student_panel_login,
    parent_panel_login: settings.parent_panel_login,
    maintenance_mode: settings.maintenance_mode,
  };
}

export function formToSettingsUpdate(values: SettingsFormValues): SettingsUpdate {
  const blankToNull = (v: string) => (v.trim() === "" ? null : v.trim());
  return {
    ...values,
    code: blankToNull(values.code),
    address: blankToNull(values.address),
    phone: blankToNull(values.phone),
    email: blankToNull(values.email),
    website: blankToNull(values.website),
    currency_code: values.currency_code.toUpperCase(),
  };
}
