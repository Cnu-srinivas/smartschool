import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StaffAttendancePage } from "@/features/hr/components/attendance-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("staff_attendance") };
}

export default function Page() {
  return <StaffAttendancePage />;
}
