import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalAccountPage } from "@/features/portal/components/account-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.account") };
}

export default function Page() {
  return <PortalAccountPage />;
}
