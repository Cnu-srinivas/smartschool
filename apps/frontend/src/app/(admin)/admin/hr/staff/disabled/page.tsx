import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { DisabledStaffPage } from "@/features/hr/components/disabled-staff-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("disabled_staff") };
}

export default function Page() {
  return <DisabledStaffPage />;
}
