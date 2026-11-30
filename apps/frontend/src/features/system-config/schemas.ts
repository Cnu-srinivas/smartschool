import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/*
 * Mirrors apps/backend/app/modules/{system_config,languages,backups,user_logs}/schemas.py.
 * Secrets are write-only: the API reports whether one is set and where it comes from.
 */

export type SecretSource = "database" | "environment";
export type SecretStorage = "database" | "environment";

/* ----------------------------------- Email ----------------------------------- */

export type SmtpSecurity = "none" | "ssl" | "starttls";
export const SMTP_SECURITY: readonly SmtpSecurity[] = ["none", "ssl", "starttls"];

export interface EmailSettings {
  enabled: boolean;
  host: string;
  port: number;
  security: SmtpSecurity;
  username: string;
  from_name: string;
  from_address: string;
  reply_to: string | null;
  timeout_seconds: number;
  password_set: boolean;
  password_source: SecretSource | null;
  secret_storage: SecretStorage;
  effective_source: "database" | "environment" | "console";
  env: {
    backend: "smtp" | "console";
    host: string;
    port: number;
    from_address: string;
    password_set: boolean;
  };
  updated_at: string | null;
}

/** PUT /email-settings. `password`: omitted = keep, "" = remove. */
export interface EmailSettingsUpdate {
  enabled: boolean;
  host: string;
  port: number;
  security: SmtpSecurity;
  username: string;
  password?: string;
  from_name: string;
  from_address: string;
  reply_to: string | null;
  timeout_seconds: number;
}

export interface MessagingTestResult {
  ok: boolean;
  via: "database" | "environment" | "console";
  provider: string;
  detail: string;
}

const HOST_RE = /^[A-Za-z0-9]([A-Za-z0-9.-]{0,253}[A-Za-z0-9])?$/;

/**
 * Messages are `validation.*` keys, except `invalidHost`, which the caller passes already
 * translated (FormMessage shows unknown keys as-is).
 */
export function makeEmailSettingsSchema(invalidHost = "invalid_host") {
  return z.object({
    enabled: z.boolean(),
    host: z.string().trim().min(1, "required").max(255, "too_long").regex(HOST_RE, invalidHost),
    port: z
      .number({ error: "required" })
      .int("invalid_number")
      .min(1, "invalid_number")
      .max(65535, "invalid_number"),
    security: z.enum(["none", "ssl", "starttls"]),
    username: z.string().trim().max(255, "too_long"),
    /** Write-only; empty = keep the stored one. */
    password: z.string().max(500, "too_long"),
    clear_password: z.boolean(),
    from_name: z.string().trim().min(1, "required").max(200, "too_long"),
    from_address: z.email("invalid_email"),
    reply_to: z.union([z.literal(""), z.email("invalid_email")]),
    timeout_seconds: z
      .number({ error: "required" })
      .int("invalid_number")
      .min(5, "invalid_number")
      .max(120, "invalid_number"),
  });
}
export type EmailSettingsFormValues = z.infer<ReturnType<typeof makeEmailSettingsSchema>>;

export function emailToForm(settings: EmailSettings): EmailSettingsFormValues {
  return {
    enabled: settings.enabled,
    host: settings.host,
    port: settings.port,
    security: settings.security,
    username: settings.username,
    password: "",
    clear_password: false,
    from_name: settings.from_name,
    from_address: settings.from_address,
    reply_to: settings.reply_to ?? "",
    timeout_seconds: settings.timeout_seconds,
  };
}

export function formToEmailUpdate(values: EmailSettingsFormValues): EmailSettingsUpdate {
  const body: EmailSettingsUpdate = {
    enabled: values.enabled,
    host: values.host.trim(),
    port: values.port,
    security: values.security,
    username: values.username.trim(),
    from_name: values.from_name.trim(),
    from_address: values.from_address.trim(),
    reply_to: values.reply_to.trim() || null,
    timeout_seconds: values.timeout_seconds,
  };
  if (values.clear_password) body.password = "";
  else if (values.password) body.password = values.password;
  return body;
}

/* ------------------------------------ SMS ------------------------------------ */

export interface SmsProviderField {
  name: string;
  label: string;
  secret: boolean;
  required: boolean;
  env_var: string | null;
}

export interface SmsProvider {
  key: string;
  label: string;
  fields: SmsProviderField[];
}

export interface SmsSecretState {
  is_set: boolean;
  source: SecretSource | null;
}

export interface SmsSettings {
  enabled: boolean;
  provider: string | null;
  options: Record<string, Record<string, string>>;
  secrets: Record<string, Record<string, SmsSecretState>>;
  providers: SmsProvider[];
  secret_storage: SecretStorage;
  env_provider: string;
  effective_source: "database" | "environment";
  updated_at: string | null;
}

/** PUT /sms-settings. Secret fields: omitted = keep, "" = remove. */
export interface SmsSettingsUpdate {
  enabled: boolean;
  provider: string;
  values: Record<string, string>;
}

export const PHONE_RE = /^\+?[0-9]{6,15}$/;

export function normalisePhone(value: string): string {
  return value.replace(/[\s\-()]/g, "");
}

/* ------------------------------- Print templates ------------------------------- */

export type PrintKind =
  "fee_receipt" | "payslip" | "marksheet" | "admit_card" | "certificate" | "general";

export interface PrintTemplate {
  kind: PrintKind;
  header_html: string;
  footer_html: string;
  header_image_file_id: number | null;
  header_image_url: string | null;
  is_configured: boolean;
  updated_at: string | null;
}

export interface PrintTemplateUpdate {
  header_html: string;
  footer_html: string;
  header_image_file_id: number | null;
}

export const PRINT_HTML_MAX = 20000;

/* --------------------------------- Currencies --------------------------------- */

export interface Currency {
  id: number;
  code: string;
  name: string;
  symbol: string;
  decimal_places: number;
  symbol_position: "before" | "after";
  /** Decimal string: units of this currency per one unit of the base currency. */
  exchange_rate: string;
  is_active: boolean;
  is_base: boolean;
  updated_at: string;
}

export interface CurrencyListParams extends ListParams {
  is_active?: boolean;
}

export interface CurrencyUpdate {
  name?: string;
  symbol?: string;
  decimal_places?: number;
  symbol_position?: "before" | "after";
  exchange_rate?: string;
  is_active?: boolean;
}

export interface ActiveCurrencies {
  base: Currency;
  items: Currency[];
}

const RATE_RE = /^\d{1,12}(\.\d{1,6})?$/;

/** `invalidRate` arrives translated (see makeEmailSettingsSchema). */
export function makeCurrencySchema(invalidRate = "invalid_number") {
  return z.object({
    name: z.string().trim().min(1, "required").max(100, "too_long"),
    symbol: z.string().trim().min(1, "required").max(8, "too_long"),
    decimal_places: z
      .number({ error: "required" })
      .int("invalid_number")
      .min(0, "invalid_number")
      .max(4, "invalid_number"),
    symbol_position: z.enum(["before", "after"]),
    exchange_rate: z
      .string()
      .trim()
      .regex(RATE_RE, invalidRate)
      .refine((value) => Number(value) > 0, invalidRate),
    is_active: z.boolean(),
  });
}
export type CurrencyFormValues = z.infer<ReturnType<typeof makeCurrencySchema>>;

/* -------------------------------- Upload rules -------------------------------- */

export type UploadCategory = "images" | "documents" | "attachments";

export interface UploadRule {
  category: UploadCategory;
  extensions: string[];
  max_bytes: number;
  available: { extension: string; content_type: string }[];
  ceiling_bytes: number;
  forbidden_extensions: string[];
  is_default: boolean;
  updated_at: string | null;
}

export interface UploadRuleUpdate {
  extensions: string[];
  max_bytes: number;
}

/* ---------------------------------- Languages ---------------------------------- */

export interface Language {
  id: number;
  code: string;
  name: string;
  native_name: string | null;
  is_rtl: boolean;
  is_enabled: boolean;
  is_builtin: boolean;
  is_default: boolean;
  override_count: number;
  created_at: string;
  updated_at: string;
}

export interface LanguageListParams extends ListParams {
  is_enabled?: boolean;
}

export interface LanguageCreate {
  code: string;
  name: string;
  native_name: string | null;
  is_rtl: boolean;
  is_enabled: boolean;
}

export interface LanguageUpdate {
  name?: string;
  native_name?: string | null;
  is_rtl?: boolean;
  is_enabled?: boolean;
}

export interface EnabledLanguage {
  code: string;
  name: string;
  native_name: string | null;
  is_rtl: boolean;
  is_default: boolean;
}

export interface EnabledLanguages {
  default: string;
  items: EnabledLanguage[];
}

export interface TranslationOverride {
  id: number;
  language_id: number;
  namespace: string;
  key: string;
  value: string;
  updated_at: string;
}

export interface TranslationOverrideUpsert {
  namespace: string;
  key: string;
  value: string;
}

export interface OverrideListParams extends ListParams {
  namespace?: string;
}

export interface LanguagePreference {
  locale: string | null;
  effective: string;
  can_change: boolean;
}

export const LOCALE_CODE_RE = /^[a-z]{2,3}(-[A-Za-z]{2,4})?$/;

export const languageFormSchema = z.object({
  code: z.string().trim().regex(LOCALE_CODE_RE, "invalid_locale"),
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  native_name: z.string().trim().max(100, "too_long"),
  is_rtl: z.boolean(),
  is_enabled: z.boolean(),
});
export type LanguageFormValues = z.infer<typeof languageFormSchema>;

/* ----------------------------------- Backups ----------------------------------- */

export type BackupStatus = "pending" | "running" | "completed" | "failed";

export interface Backup {
  id: number;
  filename: string;
  status: BackupStatus;
  trigger: "manual" | "scheduled";
  size_bytes: number | null;
  sha256: string | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_by_id: number | null;
  created_at: string;
}

export interface BackupListParams extends ListParams {
  status?: BackupStatus;
}

export interface BackupSettings {
  retention_count: number;
  schedule_enabled: boolean;
  schedule_hour: number;
  pg_dump_available: boolean;
  updated_at: string | null;
}

export interface BackupSettingsUpdate {
  retention_count: number;
  schedule_enabled: boolean;
  schedule_hour: number;
}

export interface RestoreCommand {
  command: string;
  steps: string[];
}

/* ---------------------------------- User log ---------------------------------- */

export type LoginResult = "success" | "invalid_credentials" | "locked" | "disabled";
export const LOGIN_RESULTS: readonly LoginResult[] = [
  "success",
  "invalid_credentials",
  "locked",
  "disabled",
];

export interface UserLogEntry {
  id: number;
  user_id: number | null;
  username: string;
  user_type: "staff" | "student" | "parent" | null;
  role_name: string | null;
  result: LoginResult;
  ip_address: string | null;
  user_agent: string | null;
  created_at: string;
}

export interface UserLogFilters {
  result?: LoginResult;
  user_type?: "staff" | "student" | "parent";
  date_from?: string;
  date_to?: string;
}

export type UserLogListParams = ListParams & UserLogFilters;

export interface UserLogSettings {
  retention_days: number;
  updated_at: string | null;
}

export interface PurgeResult {
  deleted: number;
  cutoff: string;
}
