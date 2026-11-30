import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { GalleryPage } from "@/features/cms/components/gallery-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("cms_gallery") };
}

export default function Page() {
  return <GalleryPage />;
}
