import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ModulesPage } from "@/features/settings/components/modules-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("settings");
  return { title: t("modules_title") };
}

export default function Page() {
  return <ModulesPage />;
}
