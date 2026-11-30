import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalProfilePage } from "@/features/portal/components/profile-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.profile") };
}

export default function Page() {
  return <PortalProfilePage />;
}
