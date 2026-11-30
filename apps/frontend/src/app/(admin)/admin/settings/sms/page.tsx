import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SmsSettingsPage } from "@/features/system-config/components/sms-settings-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("sms_settings") };
}

export default function Page() {
  return <SmsSettingsPage />;
}
