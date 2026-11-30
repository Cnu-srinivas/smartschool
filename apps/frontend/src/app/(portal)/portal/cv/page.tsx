import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalCvPage } from "@/features/student-cv/components/portal-cv-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("studentCv");
  return { title: t("portal_title") };
}

export default function Page() {
  return <PortalCvPage />;
}
