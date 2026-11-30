import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { MessageLogsPage } from "@/features/communications/components/message-logs-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("email_sms_log") };
}

export default function Page() {
  return <MessageLogsPage />;
}
