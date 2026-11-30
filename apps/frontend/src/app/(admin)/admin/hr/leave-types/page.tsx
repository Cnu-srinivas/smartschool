import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LeaveTypesPage } from "@/features/hr/components/leave-types-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("leave_types") };
}

export default function Page() {
  return <LeaveTypesPage />;
}
