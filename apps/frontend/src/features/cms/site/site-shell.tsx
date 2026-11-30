import { getTranslations } from "next-intl/server";
import type { CSSProperties, ReactNode } from "react";

import type { PublicCmsSite } from "../schemas";
import { contrastText } from "../utils";
import { SiteFooter } from "./site-footer";
import { SiteHeader } from "./site-header";

/** Theme colours from the CMS settings, exposed as CSS variables for Tailwind arbitrary values. */
export function siteThemeStyle(site: PublicCmsSite): CSSProperties {
  return {
    "--site-primary": site.primary_color,
    "--site-primary-fg": contrastText(site.primary_color),
    "--site-accent": site.accent_color,
    "--site-accent-fg": contrastText(site.accent_color),
  } as CSSProperties;
}

export async function SiteShell({ site, children }: { site: PublicCmsSite; children: ReactNode }) {
  const t = await getTranslations("cmsSite");
  return (
    <div style={siteThemeStyle(site)} className="flex min-h-svh flex-col bg-background">
      <a
        href="#main-content"
        className="sr-only z-50 rounded-md bg-background px-3 py-2 focus:not-sr-only focus:fixed focus:start-2 focus:top-2"
      >
        {t("skip_to_content")}
      </a>
      <SiteHeader site={site} />
      <main id="main-content" className="flex-1" tabIndex={-1}>
        {children}
      </main>
      <SiteFooter site={site} />
    </div>
  );
}
