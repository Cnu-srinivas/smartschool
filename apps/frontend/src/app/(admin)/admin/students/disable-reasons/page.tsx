import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LookupsPage } from "@/features/students/components/lookups-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("students");
  return { title: t("disable_reasons") };
}

export default function Page() {
  return <LookupsPage kind="disable-reasons" />;
}
