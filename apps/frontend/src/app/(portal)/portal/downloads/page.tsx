import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalDownloadsPage } from "@/features/downloads/components/portal-downloads-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.downloads") };
}

export default function Page() {
  return <PortalDownloadsPage />;
}
