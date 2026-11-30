import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { NotificationSettingsPage } from "@/features/communications/components/notification-settings-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("notification_settings") };
}

export default function Page() {
  return <NotificationSettingsPage />;
}
