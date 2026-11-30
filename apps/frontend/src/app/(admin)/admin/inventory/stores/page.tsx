import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StoresPage } from "@/features/inventory/components/masters-pages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("inventory");
  return { title: t("stores.title") };
}

export default function Page() {
  return <StoresPage />;
}
