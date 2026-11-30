import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AttendanceReportsPage } from "@/features/attendance/components/attendance-reports-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("attendance");
  return { title: t("reports_title") };
}

export default function Page() {
  return <AttendanceReportsPage />;
}
