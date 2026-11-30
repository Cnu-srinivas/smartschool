import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { NoticesPage } from "@/features/communications/components/notices-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("notice_board") };
}

export default function Page() {
  return <NoticesPage />;
}
