import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalOnlineExamsPage } from "@/features/online-exams/components/portal-online-exams";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.online_exams") };
}

export default function Page() {
  return <PortalOnlineExamsPage />;
}
