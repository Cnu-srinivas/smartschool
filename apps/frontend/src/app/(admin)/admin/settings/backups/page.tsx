import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { BackupsPage } from "@/features/system-config/components/backups-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("backup_restore") };
}

export default function Page() {
  return <BackupsPage />;
}
