import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { EventsPage } from "@/features/cms/components/events-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("cms_events") };
}

export default function Page() {
  return <EventsPage />;
}
