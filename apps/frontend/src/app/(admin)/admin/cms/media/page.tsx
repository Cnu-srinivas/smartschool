import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { MediaPage } from "@/features/cms/components/media-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("cms_media") };
}

export default function Page() {
  return <MediaPage />;
}
