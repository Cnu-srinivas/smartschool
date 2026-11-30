import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CurrenciesPage } from "@/features/system-config/components/currencies-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("currencies") };
}

export default function Page() {
  return <CurrenciesPage />;
}
