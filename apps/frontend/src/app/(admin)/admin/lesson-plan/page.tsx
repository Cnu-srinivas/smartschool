import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LessonPlanPage } from "@/features/lesson-plan/components/lesson-plan-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("lessonPlan");
  return { title: t("manage_lesson_plan") };
}

export default function Page() {
  return <LessonPlanPage />;
}
