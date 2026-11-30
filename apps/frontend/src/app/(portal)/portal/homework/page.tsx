import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalHomeworkPage } from "@/features/homework/components/portal-homework-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.homework") };
}

export default function Page() {
  return <PortalHomeworkPage />;
}
