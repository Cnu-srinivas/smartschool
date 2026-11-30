import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AnnualCalendarPage } from "@/features/calendar/components/annual-calendar-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("calendar");
  return { title: t("annual.title") };
}

export default function Page() {
  return <AnnualCalendarPage />;
}
