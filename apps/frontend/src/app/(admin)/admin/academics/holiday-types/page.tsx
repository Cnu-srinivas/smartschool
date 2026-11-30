import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { HolidayTypesPage } from "@/features/calendar/components/holiday-types-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("calendar");
  return { title: t("holiday_types.title") };
}

export default function Page() {
  return <HolidayTypesPage />;
}
