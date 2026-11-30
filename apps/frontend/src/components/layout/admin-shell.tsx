"use client";

import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Separator } from "@/components/ui/separator";
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { ForcedPasswordChange } from "@/features/auth/components/change-password-dialog";
import { NotificationBell } from "@/features/communications/components/notification-bell";
import { AcademicYearProvider } from "@/lib/academic-year";

import { AcademicYearSwitcher } from "./academic-year-switcher";
import { AdminBreadcrumbs } from "./admin-breadcrumbs";
import { AppSidebar } from "./app-sidebar";
import { AuthGate } from "./auth-gate";
import { LocaleSwitcher } from "./locale-switcher";
import { ThemeToggle } from "./theme-toggle";
import { UserMenu } from "./user-menu";

export function AdminShell({
  children,
  dir,
  defaultSidebarOpen,
}: {
  children: ReactNode;
  dir: "ltr" | "rtl";
  defaultSidebarOpen: boolean;
}) {
  const t = useTranslations("shell");
  return (
    <AuthGate allow={["staff"]}>
      <AcademicYearProvider>
        <SidebarProvider defaultOpen={defaultSidebarOpen}>
          <a
            href="#main-content"
            className="sr-only z-50 rounded-md bg-background px-3 py-2 focus:not-sr-only focus:fixed focus:start-2 focus:top-2"
          >
            {t("skip_to_content")}
          </a>
          <AppSidebar side={dir === "rtl" ? "right" : "left"} />
          <SidebarInset>
            <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center gap-2 border-b bg-background/95 px-3 backdrop-blur supports-[backdrop-filter]:bg-background/80">
              <SidebarTrigger className="-ms-1" aria-label={t("toggle_sidebar")} />
              <Separator orientation="vertical" className="me-1 data-[orientation=vertical]:h-4" />
              <AdminBreadcrumbs />
              <div className="ms-auto flex items-center gap-1">
                <AcademicYearSwitcher />
                <LocaleSwitcher />
                <ThemeToggle />
                <NotificationBell />
                <UserMenu />
              </div>
            </header>
            <main id="main-content" className="flex-1 p-4 md:p-6" tabIndex={-1}>
              {children}
            </main>
          </SidebarInset>
          <ForcedPasswordChange />
        </SidebarProvider>
      </AcademicYearProvider>
    </AuthGate>
  );
}
