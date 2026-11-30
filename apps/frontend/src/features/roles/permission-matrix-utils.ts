import { PERMISSION_ACTIONS } from "@/config/resources";

import type { CatalogModule, CatalogResource } from "./schemas";

export const key = (resource: string, action: string) => `${resource}:${action}`;

export function resourceKeys(resource: CatalogResource): string[] {
  return resource.permissions;
}

export function moduleKeys(module: CatalogModule): string[] {
  return module.resources.flatMap(resourceKeys);
}

export function allCatalogKeys(catalog: readonly CatalogModule[]): string[] {
  return catalog.flatMap(moduleKeys);
}

export type CheckState = boolean | "indeterminate";

export function checkState(keys: readonly string[], selected: ReadonlySet<string>): CheckState {
  if (keys.length === 0) return false;
  const count = keys.filter((k) => selected.has(k)).length;
  if (count === 0) return false;
  return count === keys.length ? true : "indeterminate";
}

/** Sets or clears several keys at once (row / module "select all"). */
export function setKeys(
  selected: ReadonlySet<string>,
  keys: readonly string[],
  on: boolean,
): Set<string> {
  const next = new Set(selected);
  for (const k of keys) {
    if (on) next.add(k);
    else next.delete(k);
  }
  return next;
}

/**
 * Toggles one permission. Granting add/edit/delete also grants view (you cannot edit
 * what you cannot see); revoking view revokes the others.
 */
export function togglePermission(
  selected: ReadonlySet<string>,
  resource: CatalogResource,
  action: string,
  on: boolean,
): Set<string> {
  const next = new Set(selected);
  const viewKey = key(resource.key, "view");
  if (on) {
    next.add(key(resource.key, action));
    if (action !== "view" && resource.actions.includes("view")) next.add(viewKey);
  } else {
    next.delete(key(resource.key, action));
    if (action === "view") for (const k of resourceKeys(resource)) next.delete(k);
  }
  return next;
}

/** Filters the catalog tree by resource/module label or key (case-insensitive). */
export function filterCatalog(catalog: readonly CatalogModule[], filter: string): CatalogModule[] {
  const needle = filter.trim().toLowerCase();
  if (!needle) return [...catalog];
  return catalog
    .map((module) => {
      const moduleMatch =
        module.label.toLowerCase().includes(needle) || module.key.includes(needle);
      return {
        ...module,
        resources: moduleMatch
          ? module.resources
          : module.resources.filter(
              (r) => r.label.toLowerCase().includes(needle) || r.key.includes(needle),
            ),
      };
    })
    .filter((module) => module.resources.length > 0);
}

export const MATRIX_ACTIONS = PERMISSION_ACTIONS;
