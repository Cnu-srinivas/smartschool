"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Fragment } from "react";

import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";
import { findActiveNav } from "@/lib/navigation";

interface Crumb {
  label: string;
  href?: string;
}

/** Dashboard › Group › Item (› sub-page), derived from the navigation config. */
export function AdminBreadcrumbs() {
  const t = useTranslations("nav");
  const pathname = usePathname();
  const crumbs: Crumb[] = [{ label: t("items.dashboard"), href: "/admin" }];

  if (pathname !== "/admin") {
    const { group, item } = findActiveNav(pathname);
    if (group && item) {
      crumbs.push({ label: t(`groups.${group.key}`) });
      crumbs.push({ label: t(`items.${item.key}`), href: item.href });
      if (pathname !== item.href) crumbs.push({ label: t("details") });
    }
  }

  const last = crumbs.length - 1;
  return (
    <Breadcrumb className="min-w-0">
      <BreadcrumbList className="flex-nowrap">
        {crumbs.map((crumb, index) => (
          <Fragment key={`${crumb.label}-${index}`}>
            {index > 0 ? (
              <BreadcrumbSeparator className={index < last ? "hidden md:block" : undefined} />
            ) : null}
            <BreadcrumbItem className={index < last ? "hidden md:inline-flex" : "min-w-0"}>
              {index === last || !crumb.href ? (
                <BreadcrumbPage className="truncate">{crumb.label}</BreadcrumbPage>
              ) : (
                <BreadcrumbLink asChild>
                  <Link href={crumb.href}>{crumb.label}</Link>
                </BreadcrumbLink>
              )}
            </BreadcrumbItem>
          </Fragment>
        ))}
      </BreadcrumbList>
    </Breadcrumb>
  );
}
