"use client";

import type { ReactNode } from "react";

import { PermissionDenied } from "@/components/permission-denied";
import type { PermissionKey } from "@/config/resources";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAnyPermission } from "@/lib/permissions";

interface RequirePermissionProps {
  /** Any-of. */
  perm: PermissionKey | readonly PermissionKey[];
  children: ReactNode;
}

/** Page-level guard: renders PermissionDenied instead of the page. UX only; the API enforces access. */
export function RequirePermission({ perm, children }: RequirePermissionProps) {
  const { me } = useAuth();
  const list = typeof perm === "string" ? [perm] : perm;
  if (!hasAnyPermission(me, list)) return <PermissionDenied />;
  return <>{children}</>;
}
