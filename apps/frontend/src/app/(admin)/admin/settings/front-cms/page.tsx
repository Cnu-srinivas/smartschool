import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CmsSettingsPage } from "@/features/cms/components/cms-settings-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("front_cms_settings") };
}

export default function Page() {
  return <CmsSettingsPage />;
}
