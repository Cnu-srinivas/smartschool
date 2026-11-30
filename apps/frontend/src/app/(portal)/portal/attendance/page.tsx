import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalAttendancePage } from "@/features/portal/components/attendance-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.attendance") };
}

export default function Page() {
  return <PortalAttendancePage />;
}
