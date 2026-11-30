import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { UserLogPage } from "@/features/system-config/components/user-log-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("report_user_log") };
}

export default function Page() {
  return <UserLogPage />;
}
