"use client";

import { useCallback, type ReactNode } from "react";

import { useAuth } from "@/lib/auth/auth-provider";
import type { PermissionKey, RESOURCES, ResourceKey } from "@/config/resources";
import type { Me } from "@/features/auth/schemas";

type PermissionSubject = Pick<Me, "permissions" | "role"> | null | undefined;

/** Pure check: superadmin bypasses, otherwise the exact "resource:action" must be granted. */
export function hasPermission(me: PermissionSubject, permission: PermissionKey | string): boolean {
  if (!me) return false;
  if (me.role?.is_superadmin) return true;
  return me.permissions.includes(permission);
}

export function hasAnyPermission(
  me: PermissionSubject,
  permissions: readonly (PermissionKey | string)[],
): boolean {
  return permissions.some((permission) => hasPermission(me, permission));
}

/** Actions that exist for a resource, e.g. ActionOf<"exam_result"> = "view". */
export type ActionOf<R extends ResourceKey> = (typeof RESOURCES)[R]["actions"][number];

export function toPermissionKey<R extends ResourceKey>(
  resource: R,
  action: ActionOf<R>,
): PermissionKey {
  return `${resource}:${action}` as PermissionKey;
}

export function usePermission<R extends ResourceKey>(resource: R, action: ActionOf<R>): boolean {
  const { me } = useAuth();
  return hasPermission(me, toPermissionKey(resource, action));
}

/** Returns a stable-enough checker for lists (nav filtering, row actions). */
export function useCan(): (permission: PermissionKey) => boolean {
  const { me } = useAuth();
  return useCallback((permission: PermissionKey) => hasPermission(me, permission), [me]);
}

export function useIsSuperadmin(): boolean {
  const { me } = useAuth();
  return Boolean(me?.role?.is_superadmin);
}

interface CanProps {
  /** Single permission ("students:add"), or several with `mode`. */
  perm: PermissionKey | readonly PermissionKey[];
  mode?: "any" | "all";
  fallback?: ReactNode;
  children: ReactNode;
}

/** Cosmetic UI gating; the backend is the source of truth. */
export function Can({ perm, mode = "any", fallback = null, children }: CanProps) {
  const { me } = useAuth();
  const list = typeof perm === "string" ? [perm] : perm;
  const allowed =
    mode === "all" ? list.every((p) => hasPermission(me, p)) : hasAnyPermission(me, list);
  return <>{allowed ? children : fallback}</>;
}
