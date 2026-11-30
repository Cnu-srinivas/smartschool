import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalLeavePage } from "@/features/portal/components/leave-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("nav.leave") };
}

export default function Page() {
  return <PortalLeavePage />;
}
