import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { GradingScalesPage } from "@/features/exams/components/grading-scales-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("exams");
  return { title: t("grades_title") };
}

export default function Page() {
  return <GradingScalesPage />;
}
