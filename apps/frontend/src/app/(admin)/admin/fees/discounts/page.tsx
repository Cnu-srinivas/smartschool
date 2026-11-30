import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { DiscountsPage } from "@/features/fees/components/discounts-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("fees");
  return { title: t("discounts.title") };
}

export default function Page() {
  return <DiscountsPage />;
}
