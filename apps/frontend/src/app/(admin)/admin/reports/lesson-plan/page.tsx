import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LessonPlanReportPage } from "@/features/lesson-plan/components/lesson-plan-report-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("lessonPlan");
  return { title: t("reports_title") };
}

export default function Page() {
  return <LessonPlanReportPage />;
}
