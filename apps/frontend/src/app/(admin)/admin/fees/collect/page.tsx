import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CollectFeesPage } from "@/features/fees/components/collect-fees-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("fees");
  return { title: t("collect.title") };
}

export default function Page() {
  return <CollectFeesPage />;
}
