import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AttendancePage } from "@/features/attendance/components/attendance-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("attendance");
  return { title: t("period_by_date_title") };
}

export default function Page() {
  return <AttendancePage mode="period" readOnly />;
}
