import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { HrReportsPage } from "@/features/hr/components/hr-reports-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("hr_reports") };
}

export default function Page() {
  return <HrReportsPage />;
}
