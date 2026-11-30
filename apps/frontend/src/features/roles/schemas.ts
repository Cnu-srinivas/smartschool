import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/roles/schemas.py */

export interface Role {
  id: number;
  name: string;
  description: string | null;
  /** Seeded role: cannot be deleted or renamed. */
  is_system: boolean;
  /** Superadmin bypasses every check; its permissions cannot be edited. */
  is_superadmin: boolean;
  is_active: boolean;
  /** "resource:action" keys (all keys for superadmin). */
  permissions: string[];
  user_count: number;
}

/** Sortable: name, id, created_at. */
export type RoleListParams = ListParams;

/** GET /permissions: the catalog tree from backend/app/core/permissions.py. */
export interface CatalogResource {
  key: string;
  label: string;
  actions: string[];
  permissions: string[];
}

export interface CatalogModule {
  key: string;
  label: string;
  is_core: boolean;
  resources: CatalogResource[];
}

export const roleFormSchema = z.object({
  name: z.string().trim().min(2, "min_2").max(100, "too_long"),
  description: z.string().trim().max(2000, "too_long"),
  is_active: z.boolean(),
});
export type RoleFormValues = z.infer<typeof roleFormSchema>;

/** POST /roles body. */
export interface RoleCreate {
  name: string;
  description: string | null;
  permissions?: string[];
}

/** PATCH /roles/{id} body. */
export interface RoleUpdate {
  name?: string;
  description?: string | null;
  is_active?: boolean;
}
