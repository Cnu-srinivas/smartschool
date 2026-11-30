import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalExamsPage } from "@/features/portal/components/exams-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.exams") };
}

export default function Page() {
  return <PortalExamsPage />;
}
