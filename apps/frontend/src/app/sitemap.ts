import type { MetadataRoute } from "next";

import { fetchSitemap } from "@/features/cms/public-api";
import { siteOrigin } from "@/features/cms/site/origin";

// Rendered per request (the API data is cached for 60 s): never fetched at build time.
export const dynamic = "force-dynamic";

/** sitemap.xml for the public website (empty while the website is disabled). */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const [origin, data] = await Promise.all([siteOrigin(), fetchSitemap()]);
  if (!data) return [];
  return data.entries.map((entry) => ({
    url: `${origin}${entry.path}`,
    lastModified: entry.updated_at ?? undefined,
    changeFrequency: entry.path === "/" ? "daily" : "weekly",
    priority: entry.path === "/" ? 1 : entry.path.split("/").length > 2 ? 0.6 : 0.8,
  }));
}
