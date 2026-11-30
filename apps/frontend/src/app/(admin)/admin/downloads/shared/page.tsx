import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SharesPage } from "@/features/downloads/components/shares-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("downloads");
  return { title: t("content_share_list") };
}

export default function Page() {
  return <SharesPage />;
}
