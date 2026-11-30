import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LeaveApprovalsPage } from "@/features/hr/components/leave-requests-pages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("leave_requests") };
}

export default function Page() {
  return <LeaveApprovalsPage />;
}
