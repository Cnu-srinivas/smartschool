import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AlumniReportPage } from "@/features/alumni/components/alumni-report-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("alumni");
  return { title: t("report_title") };
}

export default function Page() {
  return <AlumniReportPage />;
}
