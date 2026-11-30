import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalDashboard } from "@/features/portal/components/portal-dashboard";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.dashboard") };
}

export default function PortalHomePage() {
  return <PortalDashboard />;
}
