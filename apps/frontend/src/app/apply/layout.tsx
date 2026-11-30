import type { ReactNode } from "react";

import { LocaleSwitcher } from "@/components/layout/locale-switcher";
import { SchoolBrand } from "@/components/layout/school-brand";
import { ThemeToggle } from "@/components/layout/theme-toggle";

/** Public online-admission pages (no login). */
export default function ApplyLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-svh flex-col bg-muted/40">
      <header className="flex items-center justify-between p-4">
        <SchoolBrand />
        <div className="flex items-center gap-1">
          <LocaleSwitcher />
          <ThemeToggle />
        </div>
      </header>
      <main className="flex flex-1 justify-center p-4 pb-16">{children}</main>
    </div>
  );
}
