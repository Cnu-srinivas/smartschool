import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ScheduledPage } from "@/features/communications/components/scheduled-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("scheduled_messages") };
}

export default function Page() {
  return <ScheduledPage />;
}
