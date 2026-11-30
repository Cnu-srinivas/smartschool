import type { MetadataRoute } from "next";

import { fetchSite } from "@/features/cms/public-api";
import { siteOrigin } from "@/features/cms/site/origin";

export const dynamic = "force-dynamic";

/** robots.txt: the staff/portal areas are never indexed; the sitemap is listed when the
 * public website is enabled. */
export default async function robots(): Promise<MetadataRoute.Robots> {
  const [origin, site] = await Promise.all([siteOrigin(), fetchSite()]);
  const disallow = ["/admin", "/portal", "/login", "/forgot-password", "/reset-password"];
  if (!site?.enabled) return { rules: { userAgent: "*", disallow } };
  return {
    rules: { userAgent: "*", allow: "/", disallow },
    sitemap: `${origin}/sitemap.xml`,
    host: origin,
  };
}
