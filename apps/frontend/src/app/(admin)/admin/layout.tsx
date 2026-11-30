import { cookies } from "next/headers";
import { getLocale } from "next-intl/server";
import type { ReactNode } from "react";

import { AdminShell } from "@/components/layout/admin-shell";
import { directionFor } from "@/i18n/config";

export default async function AdminLayout({ children }: { children: ReactNode }) {
  const [store, locale] = await Promise.all([cookies(), getLocale()]);
  // shadcn sidebar persists its collapsed state in this cookie.
  const defaultSidebarOpen = store.get("sidebar_state")?.value !== "false";
  return (
    <AdminShell dir={directionFor(locale)} defaultSidebarOpen={defaultSidebarOpen}>
      {children}
    </AdminShell>
  );
}
