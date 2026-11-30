import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ExamSchedulePage } from "@/features/exams/components/exam-schedule-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("exams");
  return { title: t("schedule_title") };
}

export default function Page() {
  return <ExamSchedulePage />;
}
