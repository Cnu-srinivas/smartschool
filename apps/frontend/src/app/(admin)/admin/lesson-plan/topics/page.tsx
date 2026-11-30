import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { TopicsPage } from "@/features/lesson-plan/components/topics-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("lessonPlan");
  return { title: t("topics") };
}

export default function Page() {
  return <TopicsPage />;
}
