import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LanguagesPage } from "@/features/system-config/components/languages-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("languages") };
}

export default function Page() {
  return <LanguagesPage />;
}
