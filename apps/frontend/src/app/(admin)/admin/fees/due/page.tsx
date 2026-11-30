import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { DueFeesPage } from "@/features/fees/components/due-fees-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("fees");
  return { title: t("due.title") };
}

export default function Page() {
  return <DueFeesPage />;
}
