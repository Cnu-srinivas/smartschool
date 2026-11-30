import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/audit/schemas.py */

/** Actions recorded by the foundation; modules add their own verbs. */
export const AUDIT_ACTIONS = [
  "create",
  "update",
  "delete",
  "login",
  "login_failed",
  "logout",
  "change_password",
  "reset_password",
  "password_reset",
  "password_reset_requested",
  "set_current",
  "update_logo",
  "update_modules",
] as const;

/** Entity types recorded by the foundation; modules add their own. */
export const AUDIT_ENTITY_TYPES = [
  "user",
  "role",
  "academic_year",
  "school_settings",
  "file",
  "student",
] as const;

export interface AuditLog {
  id: number;
  actor_user_id: number | null;
  /** Actor display label captured at write time (username / name), null for system jobs. */
  actor_label: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  /** `{field: {old, new}}` for updates, a snapshot or summary otherwise; secrets are redacted. */
  changes: Record<string, unknown> | null;
  ip_address: string | null;
  user_agent: string | null;
  request_id: string | null;
  created_at: string;
}

/** Sortable: created_at, action, id. */
export interface AuditLogListParams extends ListParams {
  action?: string;
  entity_type?: string;
  entity_id?: string;
  actor_user_id?: number;
  /** ISO datetime with offset, inclusive (naive values are treated as UTC). */
  date_from?: string;
  /** ISO datetime with offset, exclusive (send the start of the next day). */
  date_to?: string;
}
