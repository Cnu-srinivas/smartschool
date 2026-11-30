import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LeaveRequestsPage } from "@/features/attendance/components/leave-requests-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("attendance");
  return { title: t("leave_title") };
}

export default function Page() {
  return <LeaveRequestsPage />;
}
