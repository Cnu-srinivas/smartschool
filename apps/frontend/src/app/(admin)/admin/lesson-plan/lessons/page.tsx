import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LessonsPage } from "@/features/lesson-plan/components/lessons-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("lessonPlan");
  return { title: t("lessons") };
}

export default function Page() {
  return <LessonsPage />;
}
