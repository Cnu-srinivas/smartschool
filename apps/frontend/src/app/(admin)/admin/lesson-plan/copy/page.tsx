import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CopyLessonsPage } from "@/features/lesson-plan/components/copy-lessons-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("lessonPlan");
  return { title: t("copy_old_lessons") };
}

export default function Page() {
  return <CopyLessonsPage />;
}
