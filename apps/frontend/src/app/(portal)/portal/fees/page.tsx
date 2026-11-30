import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalFeesPage } from "@/features/portal/components/fees-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.fees") };
}

export default function Page() {
  return <PortalFeesPage />;
}
