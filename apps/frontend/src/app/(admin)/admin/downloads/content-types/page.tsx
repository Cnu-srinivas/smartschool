import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ContentTypesPage } from "@/features/downloads/components/content-types-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("downloads");
  return { title: t("content_types") };
}

export default function Page() {
  return <ContentTypesPage />;
}
