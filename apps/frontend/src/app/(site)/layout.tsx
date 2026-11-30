import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { fetchSite } from "@/features/cms/public-api";
import { siteOrigin } from "@/features/cms/site/origin";
import { SiteShell } from "@/features/cms/site/site-shell";

export const revalidate = 60;

export async function generateMetadata(): Promise<Metadata> {
  const site = await fetchSite();
  if (!site?.enabled) return {};
  return {
    metadataBase: new URL(await siteOrigin()),
    title: { default: site.school_name, template: `%s · ${site.school_name}` },
    description: site.seo_description ?? undefined,
    icons: site.favicon_url ? { icon: site.favicon_url } : undefined,
    openGraph: { siteName: site.school_name, type: "website" },
  };
}

/** The public school website. When it is disabled (or the API is unreachable) every page,
 * including "/", redirects to the login page, as before the CMS existed. */
export default async function SiteLayout({ children }: { children: ReactNode }) {
  const site = await fetchSite();
  if (!site?.enabled) redirect("/login");
  return <SiteShell site={site}>{children}</SiteShell>;
}
