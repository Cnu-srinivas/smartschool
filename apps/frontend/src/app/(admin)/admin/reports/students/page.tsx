import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StudentReportsPage } from "@/features/student-reports/components/student-reports-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("studentReports");
  return { title: t("title") };
}

export default function Page() {
  return <StudentReportsPage />;
}
