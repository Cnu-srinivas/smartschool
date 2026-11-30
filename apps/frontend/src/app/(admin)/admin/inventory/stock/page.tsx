import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StockPage } from "@/features/inventory/components/stock-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("inventory");
  return { title: t("stock.title") };
}

export default function Page() {
  return <StockPage />;
}
