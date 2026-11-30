import { DASHBOARD_ITEM, NAVIGATION, type NavGroup, type NavItem } from "@/config/navigation";
import type { ModuleKey, PermissionKey } from "@/config/resources";

export interface NavFilterContext {
  can: (permission: PermissionKey) => boolean;
  isModuleEnabled: (module: ModuleKey) => boolean;
  attendanceMode: "daily" | "period";
}

export function isNavItemVisible(item: NavItem, group: NavGroup, ctx: NavFilterContext): boolean {
  const moduleKey = item.module === undefined ? group.module : item.module;
  if (moduleKey && !ctx.isModuleEnabled(moduleKey)) return false;
  if (item.attendanceMode && item.attendanceMode !== ctx.attendanceMode) return false;
  if (!item.permission) return true;
  const required = typeof item.permission === "string" ? [item.permission] : item.permission;
  return required.some((permission) => ctx.can(permission));
}

/** Groups with only the items the user may see; empty groups are dropped. */
export function filterNavigation(
  ctx: NavFilterContext,
  navigation: readonly NavGroup[] = NAVIGATION,
): NavGroup[] {
  const result: NavGroup[] = [];
  for (const group of navigation) {
    if (group.module && !ctx.isModuleEnabled(group.module)) continue;
    const items = group.items.filter((item) => isNavItemVisible(item, group, ctx));
    if (items.length > 0) result.push({ ...group, items });
  }
  return result;
}

export interface ActiveNav {
  group: NavGroup | null;
  item: NavItem | null;
}

function matches(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** Longest-prefix match of the current path against every nav href. */
export function findActiveNav(
  pathname: string,
  navigation: readonly NavGroup[] = NAVIGATION,
): ActiveNav {
  let best: ActiveNav = { group: null, item: null };
  let bestLength = -1;
  for (const group of navigation) {
    for (const item of group.items) {
      if (matches(pathname, item.href) && item.href.length > bestLength) {
        best = { group, item };
        bestLength = item.href.length;
      }
    }
  }
  return best;
}

export function isDashboardPath(pathname: string): boolean {
  return pathname === DASHBOARD_ITEM.href;
}
