import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { HomeworkReportPage } from "@/features/homework/components/homework-report-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("homework");
  return { title: t("report_title") };
}

export default function Page() {
  return <HomeworkReportPage />;
}
