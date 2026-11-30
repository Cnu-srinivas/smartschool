import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PagesPage } from "@/features/cms/components/pages-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("cms_pages") };
}

export default function Page() {
  return <PagesPage />;
}
