import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalTransportPage } from "@/features/transport/components/portal-transport-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("transport");
  return { title: t("portal.title") };
}

export default function Page() {
  return <PortalTransportPage />;
}
