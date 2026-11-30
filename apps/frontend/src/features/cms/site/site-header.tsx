"use client";

import { ChevronDown, GraduationCap, LogIn, Menu } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { LocaleSwitcher } from "@/components/layout/locale-switcher";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

import type { PublicCmsMenuItem, PublicCmsSite } from "../schemas";

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

function MenuLink({
  item,
  className,
  onNavigate,
}: {
  item: PublicCmsMenuItem;
  className?: string;
  onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const active = !item.external && isActive(pathname, item.href);
  const newTab = item.open_in_new_tab ? { target: "_blank", rel: "noopener noreferrer" } : {};
  if (item.external) {
    return (
      <a href={item.href} className={className} onClick={onNavigate} {...newTab}>
        {item.label}
      </a>
    );
  }
  return (
    <Link
      href={item.href}
      className={cn(className, active && "font-semibold underline underline-offset-8")}
      aria-current={active ? "page" : undefined}
      onClick={onNavigate}
      {...newTab}
    >
      {item.label}
    </Link>
  );
}

const NAV_LINK =
  "rounded-md px-3 py-2 text-sm font-medium text-[var(--site-primary-fg)] opacity-90 outline-none hover:opacity-100 focus-visible:ring-2 focus-visible:ring-[var(--site-primary-fg)]";

function DesktopNav({ items }: { items: PublicCmsMenuItem[] }) {
  const t = useTranslations("cmsSite");
  return (
    <nav aria-label={t("main_navigation")} className="hidden lg:block">
      <ul className="flex items-center gap-1">
        {items.map((item) =>
          item.children.length > 0 ? (
            <li key={`${item.label}-${item.href}`}>
              <DropdownMenu>
                <DropdownMenuTrigger className={cn(NAV_LINK, "inline-flex items-center gap-1")}>
                  {item.label}
                  <ChevronDown className="size-4" aria-hidden />
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start">
                  <DropdownMenuItem asChild>
                    <MenuLink item={item} />
                  </DropdownMenuItem>
                  {item.children.map((child) => (
                    <DropdownMenuItem key={`${child.label}-${child.href}`} asChild>
                      <MenuLink item={child} />
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            </li>
          ) : (
            <li key={`${item.label}-${item.href}`}>
              <MenuLink item={item} className={NAV_LINK} />
            </li>
          ),
        )}
      </ul>
    </nav>
  );
}

function MobileNav({ site }: { site: PublicCmsSite }) {
  const t = useTranslations("cmsSite");
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const items = site.menus.header;
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="text-[var(--site-primary-fg)] hover:bg-white/10 lg:hidden"
          aria-label={t("open_menu")}
        >
          <Menu aria-hidden />
        </Button>
      </SheetTrigger>
      <SheetContent side="right" className="overflow-y-auto">
        <SheetHeader>
          <SheetTitle>{site.school_name}</SheetTitle>
          <SheetDescription className="sr-only">{t("main_navigation")}</SheetDescription>
        </SheetHeader>
        <nav aria-label={t("main_navigation")} className="px-4">
          <ul className="space-y-1">
            <li>
              <MenuLink
                item={{
                  label: t("home"),
                  href: "/",
                  external: false,
                  open_in_new_tab: false,
                  children: [],
                }}
                className="block rounded-md px-2 py-2 hover:bg-muted"
                onNavigate={close}
              />
            </li>
            {items.map((item) => (
              <li key={`${item.label}-${item.href}`}>
                <MenuLink
                  item={item}
                  className="block rounded-md px-2 py-2 hover:bg-muted"
                  onNavigate={close}
                />
                {item.children.length > 0 ? (
                  <ul className="ms-4 space-y-1 border-s ps-2">
                    {item.children.map((child) => (
                      <li key={`${child.label}-${child.href}`}>
                        <MenuLink
                          item={child}
                          className="block rounded-md px-2 py-1.5 text-sm hover:bg-muted"
                          onNavigate={close}
                        />
                      </li>
                    ))}
                  </ul>
                ) : null}
              </li>
            ))}
          </ul>
        </nav>
        <div className="mt-4 flex flex-col gap-2 px-4 pb-6">
          {site.show_apply_link ? (
            <Button asChild>
              <Link href="/apply" onClick={close}>
                {t("apply_online")}
              </Link>
            </Button>
          ) : null}
          <Button asChild variant="outline">
            <Link href="/login" onClick={close}>
              <LogIn aria-hidden />
              {t("login")}
            </Link>
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  );
}

export function SiteHeader({ site }: { site: PublicCmsSite }) {
  const t = useTranslations("cmsSite");
  return (
    <header className="sticky top-0 z-40 bg-[var(--site-primary)] text-[var(--site-primary-fg)] shadow-sm">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-4 px-4">
        <Link
          href="/"
          className="flex min-w-0 items-center gap-2 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-[var(--site-primary-fg)]"
        >
          <span className="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-white/90 text-[var(--site-primary)]">
            {site.logo_url ? (
              // eslint-disable-next-line @next/next/no-img-element -- API-served public file
              <img src={site.logo_url} alt="" className="size-full object-contain" />
            ) : (
              <GraduationCap className="size-6" aria-hidden />
            )}
          </span>
          <span className="truncate text-lg font-semibold">{site.school_name}</span>
          <span className="sr-only">{t("go_home")}</span>
        </Link>
        <div className="ms-auto flex items-center gap-1">
          <DesktopNav items={site.menus.header} />
          {site.show_apply_link ? (
            <Button
              asChild
              size="sm"
              className="hidden bg-[var(--site-accent)] text-[var(--site-accent-fg)] hover:bg-[var(--site-accent)]/90 sm:inline-flex"
            >
              <Link href="/apply">{t("apply_online")}</Link>
            </Button>
          ) : null}
          <Button
            asChild
            size="sm"
            variant="ghost"
            className="hidden text-[var(--site-primary-fg)] hover:bg-white/10 hover:text-[var(--site-primary-fg)] sm:inline-flex"
          >
            <Link href="/login">
              <LogIn aria-hidden />
              {t("login")}
            </Link>
          </Button>
          <div className="text-[var(--site-primary-fg)] [&_button:hover]:bg-white/10 [&_button:hover]:text-[var(--site-primary-fg)]">
            <LocaleSwitcher />
            <ThemeToggle />
          </div>
          <MobileNav site={site} />
        </div>
      </div>
    </header>
  );
}
