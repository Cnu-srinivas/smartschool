import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ExamResultsPage } from "@/features/exams/components/exam-results-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("exams");
  return { title: t("results_title") };
}

export default function Page() {
  return <ExamResultsPage />;
}
