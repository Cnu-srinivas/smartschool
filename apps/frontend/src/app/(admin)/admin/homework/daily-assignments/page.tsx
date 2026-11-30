import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { DailyAssignmentsPage } from "@/features/homework/components/daily-assignments-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("homework");
  return { title: t("daily_assignments") };
}

export default function Page() {
  return <DailyAssignmentsPage />;
}
