import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalNotificationsPage } from "@/features/portal/components/notifications-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.notifications") };
}

export default function Page() {
  return <PortalNotificationsPage />;
}
