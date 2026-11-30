import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { FinanceReportsPage } from "@/features/finance/components/finance-reports-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("finance");
  return { title: t("reports.title") };
}

export default function Page() {
  return <FinanceReportsPage />;
}
