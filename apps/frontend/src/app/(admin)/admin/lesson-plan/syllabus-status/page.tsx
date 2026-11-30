import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SyllabusStatusPage } from "@/features/lesson-plan/components/syllabus-status-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("lessonPlan");
  return { title: t("syllabus_status") };
}

export default function Page() {
  return <SyllabusStatusPage />;
}
