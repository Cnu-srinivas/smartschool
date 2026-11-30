import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SystemFieldsPage } from "@/features/custom-fields/components/system-fields-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("customFields");
  return { title: t("system_title") };
}

export default function Page() {
  return <SystemFieldsPage />;
}
