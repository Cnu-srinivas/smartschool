import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalNoticesPage } from "@/features/portal/components/notices-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.notices") };
}

export default function Page() {
  return <PortalNoticesPage />;
}
