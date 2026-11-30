import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalLessonPlanPage } from "@/features/lesson-plan/components/portal-lesson-plan-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.lesson_plan") };
}

export default function Page() {
  return <PortalLessonPlanPage />;
}
