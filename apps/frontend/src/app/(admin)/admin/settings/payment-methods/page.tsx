import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { GatewaySettingsPage } from "@/features/payments/components/gateway-settings-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("payments");
  return { title: t("gateways.title") };
}

export default function Page() {
  return <GatewaySettingsPage />;
}
