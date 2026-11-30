import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { UploadRulesPage } from "@/features/system-config/components/upload-rules-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("file_types") };
}

export default function Page() {
  return <UploadRulesPage />;
}
