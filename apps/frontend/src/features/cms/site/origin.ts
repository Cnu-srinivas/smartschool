import { headers } from "next/headers";

/** The public origin of this request (used for canonical URLs, sitemap.xml and robots.txt). */
export async function siteOrigin(): Promise<string> {
  const h = await headers();
  const host = (h.get("x-forwarded-host") ?? h.get("host") ?? "localhost:3000")
    .split(",")[0]
    ?.trim();
  const forwarded = h.get("x-forwarded-proto")?.split(",")[0]?.trim();
  const proto =
    forwarded === "http" || forwarded === "https"
      ? forwarded
      : host?.startsWith("localhost") || host?.startsWith("127.")
        ? "http"
        : "https";
  return `${proto}://${host ?? "localhost:3000"}`;
}
