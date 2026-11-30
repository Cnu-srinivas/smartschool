import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalTimetablePage } from "@/features/portal/components/timetable-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.timetable") };
}

export default function Page() {
  return <PortalTimetablePage />;
}
