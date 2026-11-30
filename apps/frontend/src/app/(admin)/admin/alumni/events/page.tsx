import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AlumniEventsPage } from "@/features/alumni/components/alumni-events-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("alumni");
  return { title: t("events_title") };
}

export default function Page() {
  return <AlumniEventsPage />;
}
