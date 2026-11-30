import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { EmailSettingsPage } from "@/features/system-config/components/email-settings-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("email_settings") };
}

export default function Page() {
  return <EmailSettingsPage />;
}
