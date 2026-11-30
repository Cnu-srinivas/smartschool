import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AttendanceSettingsPage } from "@/features/attendance/components/attendance-settings-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("attendance");
  return { title: t("settings_title") };
}

export default function Page() {
  return <AttendanceSettingsPage />;
}
