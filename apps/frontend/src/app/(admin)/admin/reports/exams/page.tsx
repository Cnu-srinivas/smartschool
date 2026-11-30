import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ExamReportsPage } from "@/features/exams/components/exam-reports-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("exams");
  return { title: t("reports_title") };
}

export default function Page() {
  return <ExamReportsPage />;
}
