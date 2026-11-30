"use client";

import { Menu } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Direction } from "radix-ui";
import { useState, type ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { PORTAL_NAVIGATION, type PortalNavItem } from "@/config/portal-navigation";
import { ForcedPasswordChange } from "@/features/auth/components/change-password-dialog";
import { useFeatureFlags, useModuleEnabled } from "@/features/settings/api";
import { useMe } from "@/lib/auth/auth-provider";
import { PortalChildProvider } from "@/lib/portal-child";
import { cn } from "@/lib/utils";

import { AuthGate } from "./auth-gate";
import { ChildSwitcher } from "./child-switcher";
import { LocaleSwitcher } from "./locale-switcher";
import { SchoolBrand } from "./school-brand";
import { ThemeToggle } from "./theme-toggle";
import { UserMenu } from "./user-menu";

function isActive(pathname: string, item: PortalNavItem): boolean {
  return item.href === "/portal" ? pathname === "/portal" : pathname.startsWith(item.href);
}

function PortalNavLinks({
  vertical = false,
  onNavigate,
}: {
  vertical?: boolean;
  onNavigate?: () => void;
}) {
  const t = useTranslations("portal");
  const pathname = usePathname();
  const me = useMe();
  const isModuleEnabled = useModuleEnabled();
  const flags = useFeatureFlags();
  const panel = me.user_type === "parent" ? flags.parentPortal : flags.studentPortal;
  const items = PORTAL_NAVIGATION.filter(
    (item) =>
      (!item.module || isModuleEnabled(item.module)) &&
      (!item.feature || panel?.[item.feature] !== false),
  );

  return (
    <ul className={cn("flex gap-1", vertical ? "flex-col" : "items-center")}>
      {items.map((item) => {
        const active = isActive(pathname, item);
        const Icon = item.icon;
        return (
          <li key={item.key}>
            <Link
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-2 rounded-md px-3 py-2 text-sm whitespace-nowrap transition-colors hover:bg-muted",
                active ? "bg-muted font-medium text-foreground" : "text-muted-foreground",
              )}
            >
              <Icon className="size-4" aria-hidden />
              {t(`nav.${item.key}`)}
              {item.status === "planned" ? (
                <Badge variant="outline" className="h-4 px-1 text-[10px] font-normal">
                  {t("soon")}
                </Badge>
              ) : null}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export function PortalShell({ children }: { children: ReactNode }) {
  const t = useTranslations("portal");
  const tShell = useTranslations("shell");
  const [menuOpen, setMenuOpen] = useState(false);
  const dir = Direction.useDirection();

  return (
    <AuthGate allow={["student", "parent"]}>
      <PortalChildProvider>
        <div className="flex min-h-svh flex-col">
          <a
            href="#main-content"
            className="sr-only z-50 rounded-md bg-background px-3 py-2 focus:not-sr-only focus:fixed focus:start-2 focus:top-2"
          >
            {tShell("skip_to_content")}
          </a>
          <header className="sticky top-0 z-20 border-b bg-background/95 backdrop-blur">
            <div className="mx-auto flex h-14 max-w-7xl items-center gap-2 px-4">
              <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
                <SheetTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="lg:hidden"
                    aria-label={tShell("open_menu")}
                  >
                    <Menu aria-hidden />
                  </Button>
                </SheetTrigger>
                <SheetContent side={dir === "rtl" ? "right" : "left"} className="w-72">
                  <SheetHeader>
                    <SheetTitle>{t("menu")}</SheetTitle>
                  </SheetHeader>
                  <nav aria-label={t("menu")} className="px-2">
                    <PortalNavLinks vertical onNavigate={() => setMenuOpen(false)} />
                  </nav>
                </SheetContent>
              </Sheet>
              <Link href="/portal" className="min-w-0">
                <SchoolBrand />
              </Link>
              <div className="ms-auto flex items-center gap-1">
                <ChildSwitcher />
                <LocaleSwitcher />
                <ThemeToggle />
                <UserMenu />
              </div>
            </div>
            <nav
              aria-label={t("menu")}
              className="mx-auto hidden max-w-7xl overflow-x-auto px-4 pb-2 lg:block"
            >
              <PortalNavLinks />
            </nav>
          </header>
          <main
            id="main-content"
            tabIndex={-1}
            className="mx-auto w-full max-w-7xl flex-1 p-4 md:p-6"
          >
            {children}
          </main>
          <ForcedPasswordChange />
        </div>
      </PortalChildProvider>
    </AuthGate>
  );
}
