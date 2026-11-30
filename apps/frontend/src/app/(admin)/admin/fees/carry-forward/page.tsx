import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CarryForwardPage } from "@/features/fees/components/carry-forward-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("fees");
  return { title: t("carry.title") };
}

export default function Page() {
  return <CarryForwardPage />;
}
