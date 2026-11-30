import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { InventoryReportsPage } from "@/features/inventory/components/inventory-reports-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("inventory");
  return { title: t("reports.title") };
}

export default function Page() {
  return <InventoryReportsPage />;
}
