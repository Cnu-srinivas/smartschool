import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalCalendarPage } from "@/features/calendar/components/portal-calendar-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.calendar") };
}

export default function Page() {
  return <PortalCalendarPage />;
}
