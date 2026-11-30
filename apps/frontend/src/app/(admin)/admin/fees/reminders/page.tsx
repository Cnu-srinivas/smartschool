import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { RemindersPage } from "@/features/fees/components/reminders-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("fees");
  return { title: t("reminders.title") };
}

export default function Page() {
  return <RemindersPage />;
}
