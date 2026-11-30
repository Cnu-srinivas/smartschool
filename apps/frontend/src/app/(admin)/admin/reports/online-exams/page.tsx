import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { OnlineExamReportsPage } from "@/features/online-exams/components/online-exam-reports-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("onlineExams");
  return { title: t("reports_title") };
}

export default function Page() {
  return <OnlineExamReportsPage />;
}
