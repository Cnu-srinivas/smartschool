import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { NewsPage } from "@/features/cms/components/news-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("cms_news") };
}

export default function Page() {
  return <NewsPage />;
}
